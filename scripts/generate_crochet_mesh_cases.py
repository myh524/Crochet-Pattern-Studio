"""Reproducible centimetre/Y-up closed and open meshes; standard library only."""
import math
from pathlib import Path


CASES = {
    'gourd': [(0,.5,.5,0),(2,2.4,2.4,0),(4,2.6,2.6,0),(6,1.7,1.7,0),(8,2.2,2.2,0),(10,.5,.5,0)],
    'oval_bag': [(0,1.8,3.2,0),(1,1.8,3.2,0),(8,1.8,3.2,0)],
    'snout': [(0,.6,.6,0),(2,2,2,0),(4,2,2.6,.6),(6,2,2.6,.6),(8,2,2,0),(10,.6,.6,0)],
    'waist': [(0,2.4,2.4,0),(1,2.4,2.4,0),(3,1.5,1.5,0),(5,1.5,1.5,0),(7,2.2,2.2,0),(10,.6,.6,0)],
    'needle_fail': [(0,.08,.08,0),(10,.08,.08,0)],
    'thin_fail': [(0,.15,3,0),(10,.15,3,0)],
    'overhang_fail': [(0,.8,.8,0),(4,.8,.8,0),(4.1,4,4,0),(10,4,4,0)],
}

OPEN_CASES = {
    'open_cup_beanie': dict(rings=[(0,2.1,2.1,0),(2,2.1,2.1,0),(8,2.1,2.1,0)],bottom=True),
    'open_tube_skirt': dict(rings=[(0,3,3,0),(4,2.4,2.4,0),(8,1.9,1.9,0)]),
    'open_oval_basket': dict(rings=[(0,1.8,3.2,0),(2,1.8,3.2,0),(8,1.8,3.2,0)],bottom=True),
    'open_back_vest': dict(rings=[(0,2.5,2.5,0),(4,2.5,2.5,0),(8,2.5,2.5,0)],arc=True),
    'broken_open_shell_fail': dict(rings=[(0,2,2,0),(2,2,2,0),(4,2,2,0),(6,2,2,0),(8,2,2,0)],bottom=True,top=True,broken=True),
}


def build_open_obj(rings, bottom=False, top=False, arc=False, broken=False, segments=96):
    count=segments+1 if arc else segments
    start=-math.pi/4 if arc else 0
    span=math.pi*1.5 if arc else math.tau
    vertices=[(rx*math.cos(start+span*k/segments),y,cz+rz*math.sin(start+span*k/segments))
              for y,rx,rz,cz in rings for k in range(count)]
    faces=[]
    for i in range(len(rings)-1):
        for k in range(segments):
            j=k+1 if arc else (k+1)%count
            a=i*count; b=a+count
            if broken and i==1 and 12<=k<18:
                continue
            faces.extend([(a+k,b+k,b+j),(a+k,b+j,a+j)])
    for at_top,enabled in ((False,bottom),(True,top)):
        if not enabled or arc:
            continue
        index=len(vertices); ring=rings[-1] if at_top else rings[0]
        vertices.append((0,ring[0],ring[3])); a=(len(rings)-1)*count if at_top else 0
        for k in range(segments):
            j=(k+1)%count
            faces.append((index,a+j,a+k) if at_top else (index,a+k,a+j))
    return ('\n'.join(f'v {x:.7f} {y:.7f} {z:.7f}' for x,y,z in vertices)+'\n'+'\n'.join(f'f {a+1} {b+1} {c+1}' for a,b,c in faces)+'\n').encode()


def build_obj(rings, segments=96):
    vertices = [(0,rings[0][0],rings[0][3])]
    for y,rx,rz,cz in rings:
        vertices.extend((rx*math.cos(2*math.pi*k/segments),y,cz+rz*math.sin(2*math.pi*k/segments)) for k in range(segments))
    vertices.append((0,rings[-1][0],rings[-1][3]))
    faces = []
    for k in range(segments):
        j=(k+1)%segments
        faces.append((0,1+k,1+j))
        for i in range(len(rings)-1):
            a=1+i*segments; b=a+segments
            faces.extend([(a+k,b+k,b+j),(a+k,b+j,a+j)])
        a=1+(len(rings)-1)*segments
        faces.append((len(vertices)-1,a+j,a+k))
    return ('\n'.join(f'v {x:.7f} {y:.7f} {z:.7f}' for x,y,z in vertices)+'\n'+'\n'.join(f'f {a+1} {b+1} {c+1}' for a,b,c in faces)+'\n').encode()


def generate(destination):
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    for name,rings in CASES.items():
        (destination/(name+'.obj')).write_bytes(build_obj(rings))
    for name,params in OPEN_CASES.items():
        (destination/(name+'.obj')).write_bytes(build_open_obj(**params))


if __name__ == '__main__':
    generate(Path(__file__).resolve().parents[1]/'workspace/mesh_cases')
