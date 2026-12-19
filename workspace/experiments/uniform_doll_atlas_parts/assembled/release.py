from dress import *
from measure import *
import urllib.request as http
def release(stage):
 data=cache(stage)
 f=project(allparts())
 assert f['parts']==proj(stage)['parts']
 f['stats']=data['raw']['stats']
 save(D/'uniform.cro3d',f)
 return f
def render(p):
 with http.urlopen(url+'/uniform.cro3d') as r:
  dl=r.read();assert r.status==200 and 'attachment' in r.headers['Content-Disposition']
 file=T/'downloaded.cro3d';file.write_bytes(dl)
 assert dl==(D/'uniform.cro3d').read_bytes()
 m=solve(p,'final',file);f=read(file)
 assert m['raw']['parts']==f['parts'] and m['n']==f['stats']['totalStitches']
 save(T/'export.cro3d',m['raw'])
 print('import',sha(dl),m['raw']['stats'])
 views(p,'doll',[0,15.35,.25],46,'fsblq')
 views(p,'tailor',[0,18.25,.3],16,'fsbq')
 views(p,'collar',[0,20.45,2.2],11,'fq')
 views(p,'feet',[0,1.8,.16],13,'fsq')
 views(p,'portrait',[0,25.7,.1],17,'fq')
 snap(p,'axillaL',[3.08,19,.37],9,[.45,-.62,1])
 snap(p,'axillaR',[-3.08,19,.03],9,[-.45,-.62,1])
 visible(p,bodykeys)
 views(p,'body',[0,15.35,.25],45,'fsblq')
 views(p,'neck',[0,22.85,.1],7.8,'fsb')
 views(p,'hip',[0,12.62,.08],12.5,'fbu')
 for k,x in [('L',2.64),('R',-2.53)]:
  views(p,'shoulder'+k,[x,20.6,.18],9,'fb')
  snap(p,'shoulder'+k+'_u',[x,20.5,.18],9,[x*.12,-.75,1])
 visible(p,['coat'])
 views(p,'worn',[0,18.2,.15],16.5,'fsbltu')
 visible(p,['coat','sleeve_l','sleeve_r','lapel_l','lapel_r','lapel_band','placket','button0','button1','button2','pocket_l','pocket_r'])
 views(p,'jacket',[0,17.6,.1],25.5,'fsbq')
 visible(p,bodykeys+['coat','skirt','sleeve_l','sleeve_r'])
 views(p,'layers',[0,16.75,.1],24,'fsb')
 visible(p)
 return m
if __name__=='__main__':
 if len(sys.argv)>1:release(sys.argv[1])
 with browser(1000,1260) as p:render(p)
