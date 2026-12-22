"""Read package data without installing packages or running their contents."""

import bz2
import email.parser
import gzip
import hashlib
import io
import lzma
import plistlib
import re
import shutil
import struct
import subprocess
import tarfile
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath


MIB = 1024 * 1024
METADATA_LIMIT = 4 * MIB
BINARY_LIMIT = 160 * MIB
TAR_LIMIT = 512 * MIB
MAX_MEMBERS = 60000


def digest_file(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def command(args, data=None):
    result = subprocess.run(args, input=data, capture_output=True, timeout=45)
    if result.returncode:
        # CMS diagnostics can include private profile data. Never return that payload.
        raise ValueError(f"{Path(args[0]).name} 读取失败（退出码 {result.returncode}）")
    return result.stdout


def bounded(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("归档成员超过大小限制")
    return data


def cpu_name(cpu, subtype):
    if cpu == 0x100000c:
        return "arm64e" if subtype & 0xffffff == 2 else "arm64"
    return {12: {9: "armv7", 11: "armv7s"}.get(subtype & 0xffffff, "arm"),
            0x200000c: "arm64_32", 7: "i386", 0x1000007: "x86_64"}.get(cpu, hex(cpu))


def macho(file):
    """Read bounded Mach-O headers and load commands, including fat slices."""
    file.seek(0)
    magic = file.read(4)
    fat = {b"\xca\xfe\xba\xbe": (">", False), b"\xbe\xba\xfe\xca": ("<", False),
           b"\xca\xfe\xba\xbf": (">", True), b"\xbf\xba\xfe\xca": ("<", True)}
    offsets = [0]
    if magic in fat:
        endian, wide = fat[magic]
        count = struct.unpack(endian + "I", file.read(4))[0]
        if not 0 < count <= 32:
            raise ValueError("Mach-O 架构表无效")
        fmt = endian + ("IIQQII" if wide else "IIIII")
        offsets = [struct.unpack(fmt, file.read(struct.calcsize(fmt)))[2] for _ in range(count)]
    slices = []
    thin = {bytes.fromhex(s): (order, size) for s, order, size in [
        ("cffaedfe", "<", 32), ("cefaedfe", "<", 28), ("feedfacf", ">", 32), ("feedface", ">", 28)]}
    for offset in offsets:
        file.seek(offset)
        magic = file.read(4)
        if magic not in thin:
            raise ValueError("无效的 Mach-O 可执行文件头")
        order, size = thin[magic]
        header = file.read(size - 4)
        cpu, subtype, _, count, length = struct.unpack_from(order + "5I", header)
        if length > METADATA_LIMIT or count > 32000:
            raise ValueError("无效的 Mach-O 加载命令数量或大小")
        commands = file.read(length)
        pos = 0
        item = {"架构": cpu_name(cpu, subtype), "依赖": [], "搜索路径": []}
        for _ in range(count):
            cmd, step = struct.unpack_from(order + "II", commands, pos)
            if step < 8 or pos + step > len(commands):
                raise ValueError("Mach-O 加载命令越界")
            which = cmd & 0x7fffffff
            if which == 0x32 or which in (0x24,0x25,0x2f,0x30):
                if step < (24 if which==0x32 else 16):
                    raise ValueError("平台版本加载命令越界")
                if which==0x32:
                    platform, minimum = struct.unpack_from(order+"II",commands,pos+8)
                else:
                    platform = {0x24:1,0x25:2,0x2f:3,0x30:4}[which]
                    minimum = struct.unpack_from(order+"I",commands,pos+8)[0]
                item["平台"] = platform
                item["最低系统"] = f"{minimum >> 16}.{(minimum >> 8) & 255}.{minimum & 255}"
            if which in (0x21, 0x2c):
                item["加密标志"] = struct.unpack_from(order + "I", commands, pos + 16)[0]
            if which in (12, 13, 24, 28, 31, 32, 35):
                start = struct.unpack_from(order + "I", commands, pos + 8)[0]
                if not 8 <= start < step:
                    raise ValueError("Mach-O 路径偏移越界")
                value = commands[pos + start:pos + step].split(b"\0", 1)[0].decode(errors="replace")
                if which == 13:
                    item["安装名"] = value
                else:
                    item["搜索路径" if which == 28 else "依赖"].append(value)
                    if which == 24:
                        item.setdefault("弱依赖", []).append(value)
            pos += step
        slices.append(item)
    return slices


def arch(slices):
    return ", ".join(s["架构"] for s in slices)


def embedded_xml(file):
    """Read the XML entitlement slot of a thin Mach-O as declared requirements only."""
    file.seek(0)
    header = file.read(32)
    if header[:4] != bytes.fromhex("cffaedfe"):
        return None
    count, length = struct.unpack_from("<II", header, 16)
    if length > METADATA_LIMIT or count > 32000:
        return None
    commands = file.read(length)
    pos = 0
    for _ in range(count):
        cmd, size = struct.unpack_from("<II", commands, pos)
        if size < 8 or pos + size > len(commands):
            return None
        if cmd == 0x1d:
            offset, length = struct.unpack_from("<II", commands, pos + 8)
            if length > 16 * MIB:
                return None
            file.seek(offset)
            blob = file.read(length)
            magic, total, slots = struct.unpack_from(">III", blob)
            if magic != 0xfade0cc0 or total > len(blob) or 12 + slots * 8 > total:
                return None
            for i in range(slots):
                kind, slot = struct.unpack_from(">II", blob, 12 + 8*i)
                if kind == 5 and slot + 8 <= total:
                    marker, span = struct.unpack_from(">II", blob, slot)
                    if marker == 0xfade7171 and 8 < span <= total-slot:
                        return plistlib.loads(blob[slot+8:slot+span])
            return None
        pos += size
    return None


def signing_claims(package, member, *, all_values=False):
    """Record requested capabilities only. This read does not validate the source signature."""
    if member not in package.namelist() or package.getinfo(member).file_size > 768 * MIB:
        return None
    try:
        with package.open(member) as src:
            entitlements = embedded_xml(src)
        if entitlements is None:
            with tempfile.NamedTemporaryFile() as tmp, package.open(member) as src:
                shutil.copyfileobj(src, tmp, MIB)
                tmp.flush()
                raw = command(["/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", tmp.name])
                if not raw.strip():
                    return None
                entitlements = plistlib.loads(raw)
        if not isinstance(entitlements, dict):
            return None
        if all_values:
            return entitlements
        return {k: v for k, v in entitlements.items() if isinstance(v, (list, str, bool))}
    except (ValueError, OSError, struct.error, plistlib.InvalidFileException, subprocess.TimeoutExpired):
        return None


def imports_by_library(path, cpu):
    raw = command(["/usr/bin/nm", "-arch", cpu, "-m", "-u", str(path)])
    imports = {}
    for line in raw.decode(errors="replace").splitlines():
        match = re.search(r"\s(\S+) \(from ([^)]+)\)$", line)
        if match:
            symbol, library = match.groups()
            imports.setdefault(library, []).append(symbol)
    return imports


def plugin_contract(info):
    spec = info.get("WeChatProPluginHost")
    if not isinstance(spec, dict) or spec.get("Version") != 1 or not isinstance(spec.get("Plugins"), dict):
        return {}
    rules = {}
    for digest, rule in spec["Plugins"].items():
        if not isinstance(rule, dict) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            continue
        names = rule.get("MainLibraries")
        if isinstance(names,list) and names and all(isinstance(n,str) and Path(n).name==n and n.endswith(".dylib") for n in names):
            resources = rule.get("Resources", {})
            if isinstance(resources, dict) and all(isinstance(v,str) for v in resources.values()):
                rules[digest] = {"MainLibraries":sorted(names), "Resources":resources}
    return {"Version":1,"Plugins":rules}


def ipa(path):
    with zipfile.ZipFile(path) as package:
        entries = package.infolist()
        if len(entries) > MAX_MEMBERS:
            raise ValueError("IPA 的成员数量超过扫描限制")
        names = {e.filename for e in entries}
        if len(names) != len(entries):
            raise ValueError("IPA 含重复路径，请检查归档")
        plists = sorted(n for n in names if n.endswith((".appex/Info.plist", ".app/Info.plist"))
                        and n.startswith("Payload/"))
        main = [n for n in plists if re.fullmatch(r"Payload/[^/]+\.app/Info.plist", n)]
        if len(main) != 1:
            raise ValueError("IPA 必须包含一个主应用 Info.plist")
        prefix = main[0][:-len("Info.plist")]

        def read_info(name):
            with package.open(name) as file:
                return plistlib.loads(bounded(file, METADATA_LIMIT))

        info = read_info(main[0])
        executable = info["CFBundleExecutable"]
        if not executable or PurePosixPath(executable).name != executable:
            raise ValueError("主程序名称无效")
        with package.open(prefix + executable) as file:
            slices = macho(file)
        components = []
        for name in plists:
            if name == main[0] or not name.startswith(prefix):
                continue
            meta = read_info(name)
            rel = name[len(prefix):-len("/Info.plist")]
            point = meta.get("NSExtension", {}).get("NSExtensionPointIdentifier", "")
            component_exec = meta.get("CFBundleExecutable", "")
            binary = name[:-len("Info.plist")] + component_exec
            components.append({"执行名": component_exec, "权限声明": signing_claims(package, binary) if component_exec else None, "路径": rel, "Bundle ID": meta.get("CFBundleIdentifier", ""),
                               "类型": point or ("Watch App" if "Watch" in rel else "嵌套应用")})
        libraries = []
        for name in sorted(n for n in names if n.startswith(prefix) and n.endswith(".dylib")):
            if package.getinfo(name).file_size > BINARY_LIMIT:
                raise ValueError("动态库超过单成员扫描限制")
            with package.open(name) as file:
                checksum = digest_file(file)
            libraries.append({"路径": name[len(prefix):], "SHA256": checksum})
        embedded = prefix + "embedded.mobileprovision"
        profile_hash = ""
        if embedded in names:
            with package.open(embedded) as file:
                profile_hash = hashlib.sha256(bounded(file, METADATA_LIMIT)).hexdigest()
        metadata = {"插件资源位置": sorted(n[len(prefix):] for n in names if n.startswith(prefix+"WeChatProPluginResources/")),
                    "插件宿主约定": plugin_contract(info), "主程序名": executable, "主程序权限": signing_claims(package, prefix + executable), "内嵌描述文件摘要": profile_hash,
                    "最低 iOS": info.get("MinimumOSVersion"), "架构": arch(slices),
                    "组件": components, "动态库": libraries, "主程序加载项": slices,
                    "Framework": sorted(n[len(prefix):-len("/Info.plist")] for n in names
                                        if n.startswith(prefix) and n.endswith(".framework/Info.plist")),
                    "内嵌描述文件": prefix + "embedded.mobileprovision" in names}
        return {"name": info.get("CFBundleDisplayName") or info.get("CFBundleName") or executable,
                "version": info.get("CFBundleShortVersionString", ""), "build": info.get("CFBundleVersion", ""),
                "identifier": info.get("CFBundleIdentifier", ""), "architecture": arch(slices), "metadata": metadata}


def dylib(path):
    with path.open("rb") as file:
        slices = macho(file)
    exports = {}
    imports = {}
    for item in slices:
        cpu = item["架构"]
        for flag, dest in [("-gU", exports), ("-u", imports)]:
            lines = command(["/usr/bin/nm", "-arch", cpu, flag, "-j", str(path)]).decode(errors="replace")
            dest[cpu] = lines.splitlines()
    by_library = {s["架构"]: imports_by_library(path, s["架构"]) for s in slices}
    return {"architecture": arch(slices), "metadata": {"依赖符号": by_library, "架构": arch(slices), "切片": slices,
            "导出符号": exports, "导入符号": imports}}


def parse_filter(data):
    try:
        return plistlib.loads(data)
    except plistlib.InvalidFileException:
        xml = command(["/usr/bin/plutil", "-convert", "xml1", "-o", "-", "--", "-"], data)
        return plistlib.loads(xml)


class LimitedReader:
    def __init__(self, stream, limit):
        self.stream = stream
        self.left = limit

    def read(self, size):
        data = self.stream.read(min(size, self.left + 1))
        self.left -= len(data)
        if self.left < 0:
            raise ValueError("DEB 解压后超过扫描限制")
        return data


def tar_members(name, data, callback):
    with ExitStack() as stack:
        stream = io.BytesIO(data)
        suffix = Path(name).suffix
        if suffix == ".zst":
            import zstandard
            stream = stack.enter_context(zstandard.ZstdDecompressor(max_window_size=128*1024).stream_reader(stream))
        elif suffix in (".bz2", ".gz", ".xz", ".lzma"):
            decoder = {".gz": gzip.GzipFile, ".bz2": bz2.BZ2File, ".xz": lzma.LZMAFile, ".lzma": lzma.LZMAFile}[suffix]
            stream = stack.enter_context(decoder(fileobj=stream) if suffix == ".gz" else decoder(stream))
        elif suffix != ".tar":
            raise ValueError(f"不支持的 DEB 压缩格式 {suffix}")
        archive = stack.enter_context(tarfile.open(fileobj=LimitedReader(stream, TAR_LIMIT), mode="r|"))
        for index, member in enumerate(archive):
            if index >= MAX_MEMBERS:
                raise ValueError("DEB 的成员数量超过扫描限制")
            if member.isfile():
                callback(member, archive)


def deb(path):
    control = {}
    files, resources, libraries, filters, scripts = [], [], [], [], []
    arches = set()
    image_resources = {}

    def visit_control(m, archive):
        if PurePosixPath(m.name).name == "control":
            data = bounded(archive.extractfile(m), METADATA_LIMIT).decode()
            control.update(email.parser.Parser().parsestr(data).items())
        else:
            scripts.append(m.name)

    def visit_data(m, archive):
        files.append(m.name)
        if m.name.endswith(".dylib"):
            data = bounded(archive.extractfile(m), BINARY_LIMIT)
            with tempfile.NamedTemporaryFile(suffix=".dylib") as tmp:
                tmp.write(data)
                tmp.flush()
                details = dylib(Path(tmp.name))["metadata"]
            arches.update(s["架构"] for s in details["切片"])
            libraries.append({"路径": m.name, "SHA256": hashlib.sha256(data).hexdigest(), "切片": details["切片"],
                              "依赖符号": details["依赖符号"],
                              "导入符号数": {k: len(v) for k, v in details["导入符号"].items()}})
        elif m.name.endswith(".plist"):
            obj = parse_filter(bounded(archive.extractfile(m), METADATA_LIMIT))
            if isinstance(obj, dict) and "Filter" in obj:
                filters.append({"路径": m.name, "Filter": obj["Filter"]})
            else:
                resources.append(m.name)
        else:
            resources.append(m.name)
            if PurePosixPath(m.name).suffix.lower() == ".png" and m.size <= 16 * MIB:
                data = bounded(archive.extractfile(m), 16 * MIB)
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    image_resources[m.name] = hashlib.sha256(data).hexdigest()

    found = set()
    with path.open("rb") as raw:
        if raw.read(8) != b"!<arch>\n":
            raise ValueError("DEB 外层不是 ar 归档")
        while header := raw.read(60):
            if len(header) != 60 or header[58:] != b"`\n":
                raise ValueError("DEB 成员头损坏")
            member = header[:16].decode().strip().rstrip("/")
            size = int(header[48:58].strip())
            if not 0 <= size <= TAR_LIMIT:
                raise ValueError("DEB 成员大小无效")
            kind = member.split(".", 1)[0]
            if kind in ("data", "control") and member.startswith(kind + ".tar"):
                found.add(kind)
                tar_members(member, raw.read(size), visit_data if kind == "data" else visit_control)
            else:
                raw.seek(size, 1)
            if size % 2:
                raw.read(1)
    if found != {"data", "control"} or not control.get("Package"):
        raise ValueError("DEB 缺少 control、Package 或 data 成员")
    return {"name": control.get("Name", control["Package"]), "version": control.get("Version", ""),
            "identifier": control["Package"], "architecture": ", ".join(sorted(arches)),
            "metadata": {"作者": control.get("Author") or control.get("Maintainer"), "声明架构": control.get("Architecture"),
                         "声明依赖": control.get("Depends"), "声明冲突": control.get("Conflicts"),
                         "原始安装路径": files, "资源": resources, "PNG资源摘要":image_resources, "过滤目标": filters,
                         "动态库": libraries, "控制归档附加文件": scripts}}


def profile(path):
    if path.stat().st_size > METADATA_LIMIT:
        raise ValueError("描述文件超过大小限制")
    # Parse CMS without requesting access to private signing keys.
    data = command(["/usr/bin/openssl", "smime", "-verify", "-inform", "DER", "-noverify", "-in", str(path)])
    p = plistlib.loads(data)
    rights = p["Entitlements"]
    appid = rights.get("application-identifier", "").partition(".")[2]
    certs = []
    for cert in p.get("DeveloperCertificates", []):
        dates = command(["/usr/bin/openssl", "x509", "-inform", "DER", "-noout", "-dates"], cert)
        certs.append({"SHA1": hashlib.sha1(cert).hexdigest().upper(), "有效期": dates.decode().strip()})
    allowed = ("aps-environment", "keychain-access-groups", "com.apple.security.application-groups",
               "application-identifier", "get-task-allow", "com.apple.developer.siri")
    return {"name": p.get("Name"), "identifier": appid, "metadata": {"名称": p.get("Name"),
            "Team ID": p.get("TeamIdentifier"), "Bundle ID": appid,
            "描述文件到期": p["ExpirationDate"].isoformat() + "Z", "证书": certs,
            "注册设备数量": len(p.get("ProvisionedDevices", [])), "权限": {k: rights[k] for k in allowed if k in rights},
            "权限名称": sorted(rights), "检查范围": "CMS 内容与证书元数据；签名授权在构建预检时重新检查"}}


INSPECT = {"ipa": ipa, "deb": deb, "dylib": dylib, "profile": profile}
