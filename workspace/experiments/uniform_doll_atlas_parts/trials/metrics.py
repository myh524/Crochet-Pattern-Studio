"""Evaluate the actual workshop solve. Coordinates are cm, indices 1-based in output."""
from run_cases import *

def rnd(x):
    return round(float(x),4)

def evaluate(m):
    p=m['parts']
    seam=seams(m)
    cross=all_crossings(m)
    metrics={}
    def record(label,x):
        metrics[label]=rnd(x)
    def contact(a,b):
        return dist(points(m,a),points(m,b)).min()
    def box(k):
        return bounds(m,[k])
    def size(k):
        lo,hi=box(k)
        return hi-lo
    def last(k):
        return len(p[k]['rows'])
    def count(a,b):
        return (cross.get(a+' / '+b) or cross.get(b+' / '+a) or {}).get('n',0)
    holes=[]
    own={}
    for k,q in p.items():
        if 'p' not in q:continue
        t=tri(q)
        ij=pairs(t,t)
        own[k]=int((ij[:,0]<ij[:,1]).sum())
    record('针心总高',np.ptp(bounds(m),axis=0)[1])
    record('头宽',size('head')[0])
    record('头高',size('head')[1])
    record('身宽 / 头宽',size('torso')[0]/size('head')[0])
    record('两脚最低点差',abs(box('leg_l')[0,1]-box('leg_r')[0,1]))
    record('脚底中心前后差',abs(piv(m,'leg_l',1)[2]-piv(m,'leg_r',1)[2]))
    record('颈圈对针最远',seam['neck']['nearest'][2])
    record('头身相交对',count('torso','head'))
    record('身臂腿网格自交对',own['torso'])
    for s,label in [('l','左'),('r','右')]:
        leg='leg_'+s
        ear='ear_'+s
        record(label+'脚 R3 比末圈前移',piv(m,leg,3)[2]-piv(m,leg,last(leg))[2])
        base='root_'+s if 'root_'+s in p else ear
        record(label+'耳根与头最近',contact(base,'head'))
        if 'hood' in p:
            record(label+'耳根与帽相交对',count(base,'hood'))
            if base!=ear:record(label+'耳片与穿片最近',contact(ear,base))
        record(label+'耳根与头相交对',count(base,'head'))
    material=stretch(m)
    record('衣层伸长峰值',max(i['peak'] for i in material.values()))
    record('衣层超限计数',sum(i['over'] for i in material.values()))
    if 'scarf' in p:
        record('耳尖超出头顶',max(box('ear_'+s)[1,1] for s in 'lr')-box('head')[1,1])
        record('双耳最近',contact('ear_l','ear_r'))
        record('耳尖中心横距',abs(piv(m,'ear_l',1)[0]-piv(m,'ear_r',1)[0]))
        record('耳心独立片穿耳对',sum(count('inside_'+s,'ear_'+s) for s in 'lr'))
        for i in '01':
            record('穗'+str(int(i)+1)+'与围圈最近',contact('tie'+i,'scarf'))
            record('穗'+str(int(i)+1)+'与围圈相交对',count('tie'+i,'scarf'))
        record('尾球与身最近',contact('tail','torso'))
        record('围圈与下颌最近',contact('scarf','head'))
    else:
        q=p['hood']
        for ids in sorted(boundaries(q),key=len):
            a=points(m,'hood')[ids]
            holes.append(dict(n=len(ids),center=a.mean(0).round(4).tolist(),
                              span=np.ptp(a,axis=0).round(4).tolist()))
        record('含耳帽宽',np.ptp(bounds(m,['hood','ear_l','ear_r']),axis=0)[0])
        record('帽顶比头顶高',box('hood')[1,1]-box('head')[1,1])
        record('帽与头相交对',count('hood','head'))
        record('帽与斗篷相交对',count('hood','cape'))
        record('耳片与帽相交对',sum(count('ear_'+s,'hood') for s in 'lr'))
        record('吻部与头相交对',count('muzzle','head'))
        record('吻部与头最近',contact('muzzle','head'))
        record('鼻尖与吻部最近',contact('nose','muzzle'))
        record('斗篷宽',size('cape')[0])
        record('斗篷高',size('cape')[1])
        record('帽自交对',own['hood'])
        record('衣与身臂腿相交对',count('cape','torso'))
        for title,i in [('首行',1),('中间行',(last('cape')+1)//2),('下摆',last('cape'))]:
            record(title+'前襟横距',np.ptp(points(m,'cape',i)[[0,-1],0]))
        record('双掌露出最少高度',box('cape')[0,1]-max(box('arm_'+s)[0,1] for s in 'lr'))
        record('蘑菇盖与斗篷最近',contact('button','cape'))
        record('菇柄与菇盖最近',contact('stem','button'))
    return dict(metrics=metrics,intersections=cross,selfCrossings=own,holes=holes,
                seams=seam,stretch=material,parts=report(m))

if __name__=='__main__':
    for name in sys.argv[1:]:
        result=evaluate(cache(name))
        save(w.T/(name+'-metrics.json'),result)
        print(name,result['metrics'],{k:v['n'] for k,v in result['intersections'].items()},result['selfCrossings'])
