"""Cross-section checks using only solved needles and measured open boundary edges."""
from metrics import *
from review import B, cases

def slot(m,side):
    q=m['parts']['hood']
    hood=points(m,'hood')
    ids=next(set(group) for group in boundaries(q) if len(group)==21
             and (hood[group,0].mean()>0)==(side=='l'))
    tab='root_'+side
    rim=[(i,j) for (i,j),n in edges(np.array(q['t']).reshape(-1,3)).items()
         if n==1 and i in ids and j in ids]
    assert len(rim)==len(ids)
    def local(pt):
        x,y,z=pt
        return np.array([(abs(x)-y)/np.sqrt(2),(abs(x)+y)/np.sqrt(2),z])
    def measure(pt):
        u,r,z=local(pt)
        cuts=[]
        for i,j in rim:
            a,b=local(hood[i]),local(hood[j])
            if min(a[0],b[0])<=u<max(a[0],b[0]):
                cuts.append(a+(b-a)*(u-a[0])/(b[0]-a[0]))
        assert len(cuts)==2
        a,b=sorted(cuts,key=lambda p:p[2])
        fraction=(z-a[2])/(b[2]-a[2])
        return r-(a[1]+fraction*(b[1]-a[1])),fraction,b[2]-a[2]
    line=[piv(m,tab,i) for i in [1,2,3]]
    d=[measure(pt)[0] for pt in line]
    assert d[0]<0<d[-1]
    a,b=next((a,b) for a,b in zip(line,line[1:]) if measure(a)[0]<=0<measure(b)[0])
    for _ in range(24):
        c=(a+b)/2
        if measure(c)[0]<0:a=c
        else:b=c
    _,fraction,gap=measure(c)
    assert 0<fraction<1,(side,fraction)
    return dict(boundaryEdges=len(rim),rootRowDistances=[rnd(i) for i in d],
                throughAt=c.round(4).tolist(),fraction=rnd(fraction),gapZ=rnd(gap))

def run():
    data=read(ROOT/'verification.json')
    summary={}
    for animal,rev,loose,name in cases():
        item=data['files'][name]
        assert item['sha256']==sha((B/(name+'.cro3d')).read_bytes())
        out={k:item[k] for k in ['count','stitches','sha256','errors','warnings','status','attachment','ms']}
        summary[name]=out
        if loose:continue
        m=cache(name)
        assert item['rows']==data['files'][name+'-flat']['rows']
        out.update({k:item[k] for k in ['metrics','selfCrossings','intersections','holes']})
        for s in 'lr':
            a=points(m,'leg_'+s,3)
            out['toe_'+s]=dict(frontIndex=int(a[:,2].argmax()+1),frontZ=rnd(a[:,2].max()))
            if animal=='bear' and rev:
                out['slot_'+s]=slot(m,s)
                print(s,out['slot_'+s])
    save(ROOT/'summary.json',summary)

if __name__=='__main__':run()
