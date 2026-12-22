require_relative "release_progress"
require "json"
require "open3"
require "openssl"
require "base64"
require "fileutils"
require "uri"

class PgyRelease
  UI = FastlaneCore::UI
  ROOT = File.expand_path("..", __dir__)
  API = "https://www.pgyer.com/apiv2/app"

  def sign_ipa(input)
    source = File.expand_path(input || "LatestBuild/HookHongguo.app", ROOT)
    @progress ||= ReleaseProgress.new(1)
    @progress.stage("重签并导出 IPA") do
      UI.message("MonkeyDev 产物 #{source}")
      target = nil
      Open3.popen2e("python3", "-u", File.join(__dir__, "resign_ipa.py"), source) do |stdin, output, wait|
        stdin.close
        output.each_line do |line|
          text = line.chomp
          UI.message(text)
          @progress.detail = text if text.start_with?("[重签]")
          @signing_type = text.delete_prefix("签名类型 ") if text.start_with?("签名类型 ")
          target = text if text.end_with?(".ipa")
        end
        raise "重签失败，请查看上方签名日志" unless wait.value.success?
      end
      raise "未找到重签产物" unless target && File.file?(target)
      target
    end
  end

  def run(options)
    @hook = ENV["FEISHU_WEBHOOK"].to_s.strip
    if @hook.empty? && UI.interactive?
      prompt = options[:receipt] ? "请输入飞书机器人 Webhook" : "请输入飞书机器人 Webhook（直接回车只上传蒲公英）"
      @hook = UI.input(prompt).to_s.strip
    end
    if @hook.empty?
      raise "补发通知需要配置 FEISHU_WEBHOOK" if options[:receipt]
      UI.important("未配置飞书机器人，本次只上传蒲公英，保留通知记录供补发")
    elsif !@hook.match?(%r{\Ahttps://open\.feishu\.cn/open-apis/bot/v2/hook/[^/\s]+\z})
      raise "飞书 Webhook 格式错误，请填写完整的飞书群机器人地址"
    end
    @progress = ReleaseProgress.new(options[:receipt] ? 1 : (@hook.empty? ? 4 : 5))
    if options[:receipt]
      return @progress.stage("补发飞书卡片") { notify(File.expand_path(options[:receipt], ROOT)) }
    end

    @key = ENV["PGY_API_KEY"].to_s.strip
    raise "请配置 PGY_API_KEY" if @key.empty?
    ipa = sign_ipa(options[:ipa])
    notes = options[:desc].to_s.strip
    notes = File.basename(ipa, ".ipa") if notes.empty?
    UI.message("上传 #{ipa}，更新说明 #{notes}")
    data = upload(ipa, notes)
    shortcut = data.fetch("buildShortcutUrl").to_s.strip
    raise "蒲公英未返回下载链接" if shortcut.empty?
    url = shortcut.start_with?("https://") ? shortcut : "https://www.pgyer.com/#{shortcut}"
    UI.success("蒲公英上传成功 #{url}")
    receipt = {
      "version" => "#{data['buildVersion']} (#{data['buildVersionNo'] || data['buildBuildVersion']})",
      "signing" => @signing_type,
      "size" => format("%.1f MB", File.size(ipa) / 1048576.0),
      "updated" => Time.now.strftime("%Y-%m-%d %H:%M:%S"),
      "notes" => notes,
      "url" => url
    }
    path = File.join(__dir__, "receipts", "#{Time.now.strftime('%Y%m%d-%H%M%S')}-#{Process.pid}.json")
    FileUtils.mkdir_p(File.dirname(path))
    File.write(path, JSON.pretty_generate(receipt))
    if @hook.empty?
      UI.important("飞书尚未通知，补发命令 fastlane pgy receipt:\"#{path}\"")
      return
    end
    @progress.stage("发送飞书卡片") { notify(path) }
  end

  def request(url, *args, timeout: 60)
    body, error, status = Open3.capture3("curl", "-q", "-fsS", "--proto", "=https",
      "--connect-timeout", "15", "--max-time", timeout.to_s, *args, url)
    raise "请求失败 #{error}" unless status.success?
    JSON.parse(body)
  end

  def upload(ipa, notes)
    data = @progress.stage("获取蒲公英上传凭证") do
      token = request("#{API}/getCOSToken", "--form-string", "_api_key=#{@key}",
        "--form-string", "buildType=ios", "--form-string", "buildUpdateDescription=#{notes}")
      raise "获取蒲公英凭证失败 #{token}" unless token["code"].to_s == "0"
      token.fetch("data")
    end
    fields = data.fetch("params").flat_map { |k, v| ["--form-string", "#{k}=#{v}"] }
    # Stream the IPA directly from disk. Quote curl's multipart filename syntax.
    quoted = ipa.gsub(/[\\"]/) { |c| "\\#{c}" }
    @progress.stage("上传 IPA") do
      size = File.size(ipa)
      UI.message(format("待上传 %.1f MB，每 5 秒更新进度", size / 1048576.0))
      Open3.popen3({ "LC_ALL" => "C" }, "curl", "-q", "--proto", "=https",
        "--connect-timeout", "20", "--max-time", "1800", "-o", "/dev/null", "-w", "%{http_code}",
        *fields, "-F", %Q(file=@"#{quoted}"), data.fetch("endpoint")) do |stdin, stdout, stderr, wait|
        stdin.close
        error = @progress.track_upload(stderr, size)
        code = stdout.read.strip
        raise "IPA 上传失败 HTTP #{code} #{error}" unless wait.value.success? && code == "204"
        UI.message(format("已上传 100%% | %.1f MB | HTTP 204", size / 1048576.0))
      end
    end
    @progress.stage("等待蒲公英解析") { wait_for_build(data.fetch("key")) }
  end

  def wait_for_build(key)
    60.times do |index|
      @progress.detail = "第 #{index + 1}/60 次查询"
      result = request("#{API}/buildInfo", "-G", "--data-urlencode", "_api_key=#{@key}",
        "--data-urlencode", "buildKey=#{key}")
      return result.fetch("data") if result["code"].to_s == "0"
      raise "蒲公英解析失败 #{result}" unless %w[1246 1247].include?(result["code"].to_s)
      sleep 2
    end
    raise "等待蒲公英解析超时，请先查看蒲公英后台"
  end

  def read_receipt(path)
    text = File.read(path)
    return JSON.parse(text) if File.extname(path) == ".json"

    # 旧版回执只记录蒲公英构建序号，未记录签名类型。
    {
      "version" => text[/^版本：(.+)$/, 1],
      "size" => text[/^大小：(.+)$/, 1],
      "updated" => File.mtime(path).strftime("%Y-%m-%d %H:%M:%S"),
      "notes" => text[/^更新说明：(.*)\n下载：/m, 1],
      "url" => text[/^下载：(https:\/\/\S+)\s*\z/, 1]
    }
  end

  def notify(path)
    receipt = read_receipt(path)
    url = receipt.fetch("url")
    raise "回执缺少下载地址" unless url.to_s.start_with?("https://")
    app = "红果Pro"
    content = [
      "应用：#{app}",
      "版本：#{receipt['version']}",
      "签名：#{receipt['signing'] || '未记录'}",
      "大小：#{receipt['size']}",
      "更新时间：#{receipt['updated']}",
      "更新内容：",
      receipt["notes"].to_s[0, 2000],
      "下载地址：#{url}"
    ].join("\n")
    payload = {
      msg_type: "interactive",
      card: {
        header: { title: { tag: "plain_text", content: "#{app} iOS 内测包发布成功" } },
        elements: [
          { tag: "div", text: { tag: "plain_text", content: content } },
          { tag: "action", actions: [
            { tag: "button", type: "primary", url: url,
              text: { tag: "plain_text", content: "下载#{app}" } }
          ] }
        ]
      }
    }
    secret = ENV["FEISHU_SECRET"].to_s.strip
    unless secret.empty?
      timestamp = Time.now.to_i.to_s
      payload[:timestamp] = timestamp
      payload[:sign] = Base64.strict_encode64(OpenSSL::HMAC.digest("SHA256", "#{timestamp}\n#{secret}", ""))
    end
    result = request(@hook, "-H", "Content-Type: application/json", "--data-binary", JSON.generate(payload))
    raise result.to_s unless result.fetch("code", result["StatusCode"]).to_s == "0"
    UI.success("飞书通知已发送，记录保存在 #{path}")
  rescue StandardError => e
    raise "飞书通知失败 #{e.message}\n仅重发通知可运行 fastlane pgy receipt:\"#{path}\""
  end
end
