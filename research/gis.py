import json,subprocess,urllib.parse
B='https://cpudgiapp.bangkok.go.th/arcgis/rest/services'
def get(path,**q):
    q.setdefault('f','pjson')
    u=B+'/'+urllib.parse.quote(path)+'?'+urllib.parse.urlencode(q)
    r=subprocess.run(['curl','-sS','-m','60','-A','mcp-client/1.0',u],capture_output=True,text=True)
    if r.returncode: raise RuntimeError(r.stderr.strip())
    return json.loads(r.stdout)
