"""Small transport batches for the GitHub connector; no credentials or network."""
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'exports/iccad2026-floorplanning-baseline-guide'


def main():
    names = json.loads((ROOT/'tmp/research/publish_selected.json').read_text())
    batches, current, size = [], [], 0
    for item in names:
        if current and size+item['bytes']>1500000:
            batches.append(current)
            current, size = [], 0
        current.append(item)
        size+=item['bytes']
    if current:
        batches.append(current)
    cache = ROOT/'tmp/research/publish_transport'
    if len(sys.argv)>1 and sys.argv[1]=='prepare':
        import hashlib
        cache.mkdir(parents=True, exist_ok=True)
        plan=[]
        for index, batch in enumerate(batches):
            payload=[]
            for item in batch:
                data=(DEST/item['path']).read_bytes()
                binary=Path(item['path']).suffix in {'.zip','.png','.npz','.jpg','.pdf'}
                payload.append({**item,'binary':binary,'content':base64.b64encode(data).decode() if binary else data.decode('utf-8')})
            encoded=json.dumps(payload,ensure_ascii=True)
            (cache/f'{index}.json').write_text(encoded,encoding='ascii')
            plan.append({'batch':index,'characters':len(encoded),'parts':(len(encoded)+399999)//400000,
                         'sha256':hashlib.sha256(encoded.encode('ascii')).hexdigest(),'files':len(batch)})
        (cache/'plan.json').write_text(json.dumps(plan))
        print(json.dumps({'batches':len(plan),'files':len(names),'characters':sum(p['characters'] for p in plan)}))
        return
    if len(sys.argv)>1 and sys.argv[1]=='cached':
        encoded=(cache/f'{int(sys.argv[2])}.json').read_text(encoding='ascii')
        start=int(sys.argv[3])*400000
        print(encoded[start:start+400000],end='')
        return
    if len(sys.argv)==1:
        print(json.dumps({'batches':len(batches),'files':len(names)}))
        return
    payload=[]
    for item in batches[int(sys.argv[1])]:
        data=(DEST/item['path']).read_bytes()
        binary=Path(item['path']).suffix in {'.zip','.png','.npz','.jpg','.pdf'}
        payload.append({**item,'binary':binary,'content':base64.b64encode(data).decode() if binary else data.decode('utf-8')})
    encoded=json.dumps(payload,ensure_ascii=True)
    if len(sys.argv)>2 and sys.argv[2]=='meta':
        print(json.dumps({'characters':len(encoded),'parts':(len(encoded)+399999)//400000}))
    elif len(sys.argv)>2:
        start=int(sys.argv[2])*400000
        print(encoded[start:start+400000],end='')
    else:
        print(encoded)


if __name__=='__main__':
    main()
