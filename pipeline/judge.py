"""Judge recheck quotes: does the quote show a free (non-trial) plan with API access?
usage: judge.py <keys.txt> <providers_dir>
"""
import json,glob,concurrent.futures as cf,sys
from research import belt, parse_obj
SYS="""You judge one claim. A vendor's API access was labelled "free_tier" (some API use free) on the strength of a quote.
Does the QUOTE itself show that a FREE plan (not a free trial, not a demo/sandbox/test environment, not a paid plan's included allowance, not a personal-plan feature unrelated to the API) includes access to the vendor's API?
Reply ONE JSON object: {"verdict": "free_tier" | "plan_gated" | "unknown", "why": "one line"}.
free_tier: the quote shows a free plan with API access. plan_gated: the quote shows API access only via trial, test environment, or paid plans. unknown: the quote doesn't decide."""
moved=[l.strip() for l in open(sys.argv[1])]
def j(k):
    r=None
    for p in glob.glob(sys.argv[2]+'/*.json'):
        x=json.load(open(p))
        if x['key']==k: r,path=x,p;break
    c=r['commercial']
    out=parse_obj(belt("anthropic/claude-sonnet-5-5",{"system_prompt":SYS,"text":json.dumps({"vendor":r.get('name'),"quote":c.get('api_access_quote'),"url":c.get('api_access_url')}),"stream":False,"temperature":0,"reasoning_effort":"low","max_tokens":300}).get('response'))
    return k,path,out
with cf.ThreadPoolExecutor(12) as ex:
    for k,path,o in ex.map(j,moved):
        r=json.load(open(path)); c=r['commercial']
        if o['verdict']!='free_tier':
            c['api_access']=o['verdict']; c['judged']=o['why']
            if o['verdict']=='unknown': c['confidence']='low'
            json.dump(r,open(path,'w'),indent=1,sort_keys=True)
        print(k,o['verdict'],'|',o['why'][:120])
