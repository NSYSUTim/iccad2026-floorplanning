"""Validate prepared publication artifacts, archives, links and secret patterns."""
import hashlib
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'exports/iccad2026-floorplanning-baseline-guide'


def main():
    records = json.loads((ROOT/'tmp/research/publish_records.json').read_text())
    bad = []
    scanned_bytes = 0
    archives = 0
    patterns = [rb'gh[pousr]_[A-Za-z0-9]{30,}', rb'github_pat_[A-Za-z0-9_]{35,}',
                rb'sk-proj-[A-Za-z0-9_-]{30,}', rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----']
    def scan(label, data):
        nonlocal scanned_bytes
        scanned_bytes += len(data)
        if any(re.search(p, data) for p in patterns): bad.append(label)
    for r in records:
        path = DEST/r['path']
        assert path.resolve().is_relative_to(DEST.resolve())
        data = path.read_bytes()
        assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest() == r['git_sha']
        assert len(data) == r['bytes']
        scan(r['path'], data)
        if path.suffix == '.zip':
            with zipfile.ZipFile(path) as archive:
                assert archive.testzip() is None
                for name in archive.namelist():
                    assert not name.startswith(('/', '\\')) and '..' not in Path(name).parts
                    scan(r['path']+'!'+name, archive.read(name))
            archives += 1
    assert not bad, ('Secret-shaped content', bad)
    checked_links, missing = 0, []
    reports = ['research/docs/RESEARCH_CLOSEOUT_REPORT.md', 'research/docs/DISCUSSION_CLAIM_AUDIT.md',
        'AI_REVIEW_START_HERE.md', 'research/results/fair_comparison/REPORT.md',
        'research/results/fair_comparison/SENSITIVITY.md', 'research/results/contact_canonicalization/REPORT.md',
        'research/docs/REPRODUCING_FAIR_COMPARISON.md']
    for name in reports:
        path = DEST/name
        for url in re.findall(r'\]\(([^\s)]+)\)', path.read_text(encoding='utf-8')):
            if url.startswith(('https://', 'http://', '#', 'mailto:')): continue
            target = unquote(url.split('#', 1)[0])
            if not target: continue
            checked_links += 1
            if not (path.parent/target).exists(): missing.append([name, url])
    assert not missing, ('Missing local links', missing)
    result = {'files': len(records), 'archives_crc_verified': archives, 'scanned_bytes_including_archive_members': scanned_bytes,
        'linked_local_targets_checked': checked_links, 'missing_links': missing, 'secret_pattern_matches': len(bad)}
    (ROOT/'tmp/research/export_validation.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__': main()
