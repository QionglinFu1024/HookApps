"""Re-sign a draft IPA as bear.wcpro.com with the same profile the published package used (for a package that is the
published one plus one change in the injected library, to be installed over the published app).
This is the documented snippet from docs/真机测试工程说明.md («WechatPro（bear.wcpro.com）的做法»): the bundle-id
constant is swapped in memory only, no file is changed, and nothing is uploaded (release_cf.main() is not called).
usage: resign_wcpro.py <draft.ipa> <profile.mobileprovision> <output.ipa>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
import scripts.resign_ipa as r
from scripts import release_cf

r.BUNDLE_ID = 'bear.wcpro.com'            # 只在内存里，不改文件
release_cf.BUNDLE_ID = 'bear.wcpro.com'
draft, profile, out = (Path(a) for a in sys.argv[1:4])
print(r.resign_ipa(draft, profile, out))
print(release_cf.read_ipa(out))
