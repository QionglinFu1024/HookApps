# frozen_string_literal: true

class ReleaseProgress
  UI = FastlaneCore::UI

  def initialize(total)
    @total = total
    @index = 0
    @started = now
  end

  def now
    Process.clock_gettime(Process::CLOCK_MONOTONIC)
  end

  def duration(seconds)
    format("%02d:%02d", seconds.to_i / 60, seconds.to_i % 60)
  end

  def stage(name)
    @index += 1
    title = "[#{@index}/#{@total}] #{name}"
    started = now
    @detail = "处理中"
    UI.message(title)
    ticker = Thread.new do
      loop do
        sleep 5
        detail = @detail
        UI.message("#{title} | #{detail.respond_to?(:call) ? detail.call : detail} | 已用 #{duration(now - started)}")
      end
    end
    begin
      result = yield
    ensure
      ticker.kill.join
    end
    UI.success("#{title} 完成 | 本步 #{duration(now - started)} | 累计 #{duration(now - @started)}")
    result
  rescue StandardError => e
    UI.error("#{title} 失败 | 本步 #{duration(now - started)} | 累计 #{duration(now - @started)} | #{e.message}")
    raise
  end

  attr_writer :detail

  # curl 默认进度表中第 5、6 列是上传百分比和累计发送量，数值经过取整。
  def track_upload(stream, total)
    started = changed = now
    sent = percent = 0
    @detail = lambda do
      elapsed = now - started
      idle = (now - changed).to_i
      if percent == 100
        "已发送 100%，等待服务器确认"
      elsif sent.zero?
        "等待上传数据#{idle >= 15 ? "，已等待 #{idle} 秒" : ""}"
      else
        speed = sent / elapsed
        eta = duration((total - sent) / speed)
        status = idle >= 15 ? "进度读数 #{idle} 秒未变化" : "预计剩余 #{eta}"
        format("%d%% | %.1f/%.1f MB | 平均 %.2f MB/s | %s",
               percent, sent / 1048576.0, total / 1048576.0, speed / 1048576.0, status)
      end
    end
    errors = []
    stream.each_line("\r") do |chunk|
      chunk.each_line do |line|
        fields = line.split
        next if fields.empty?
        if fields[4]&.match?(/\A\d+\z/) && (value = fields[5]&.match(/\A([\d.]+)([kKMGT]?)\z/))
          bytes = value[1].to_f * 1024**["", "K", "M", "G", "T"].index(value[2].upcase)
          changed = now if bytes > sent || fields[4].to_i > percent
          sent = [bytes, total].min
          percent = fields[4].to_i
        elsif line.include?("curl:")
          errors << line.strip
        end
      end
    end
    errors.join("\n")
  end
end
