"""Conservative boundary-loop classification for axis-sliced crochet shells."""
from collections import Counter, defaultdict
import math


def classify_boundaries(mesh, axis=1):
    vertices=[tuple(round(x,6) for x in p) for p in mesh.vertices]
    incidence=Counter()
    for face in mesh.triangles:
        points=[vertices[i] for i in face]
        for a,b in zip(points,points[1:]+points[:1]):
            incidence[tuple(sorted((a,b)))]+=1
    boundary=[edge for edge,n in incidence.items() if n==1]
    graph=defaultdict(set)
    for a,b in boundary:
        graph[a].add(b);graph[b].add(a)
    todo=set(graph); loops=[]
    while todo:
        component={todo.pop()}; stack=list(component)
        while stack:
            for p in graph[stack.pop()]:
                if p in todo:
                    todo.remove(p);component.add(p);stack.append(p)
        loops.append(component)
    lo=min(p[axis] for p in vertices); hi=max(p[axis] for p in vertices)
    tolerance=max(1e-5,(hi-lo)*.001)
    bottom=top=False; invalid=0; seam=False
    transverse=[k for k in range(3) if k!=axis]
    def complete_rim(loop,height):
        terminal=[p for p in vertices if abs(p[axis]-height)<=tolerance]
        return all(max(p[k] for p in loop)-min(p[k] for p in loop)>=.8*(max(p[k] for p in terminal)-min(p[k] for p in terminal)) for k in transverse)
    for loop in loops:
        if any(len(graph[p])!=2 for p in loop):
            invalid+=1;continue
        if all(abs(p[axis]-lo)<=tolerance for p in loop):
            if not complete_rim(loop,lo): invalid+=1;continue
            if bottom: invalid+=1
            bottom=True;continue
        if all(abs(p[axis]-hi)<=tolerance for p in loop):
            if not complete_rim(loop,hi): invalid+=1;continue
            if top: invalid+=1
            top=True;continue
        edges=[(a,b) for a,b in boundary if a in loop]
        reaches_ends=min(p[axis] for p in loop)<=lo+tolerance and max(p[axis] for p in loop)>=hi-tolerance
        # A regular longitudinal slit has precisely two monotone rails, joined
        # only by the two terminal arcs. Interior horizontal hole edges fail.
        interior=[(a,b) for a,b in edges if not (abs(a[axis]-lo)<=tolerance and abs(b[axis]-lo)<=tolerance) and not (abs(a[axis]-hi)<=tolerance and abs(b[axis]-hi)<=tolerance)]
        monotone=all(abs(a[axis]-b[axis])>tolerance for a,b in interior)
        crossings=[sum(min(a[axis],b[axis])<lo+(hi-lo)*f<max(a[axis],b[axis]) for a,b in interior) for f in (.071,.231,.419,.613,.877,.953)]
        if reaches_ends and monotone and all(n==2 for n in crossings) and not seam:
            seam=True
        else:
            invalid+=1
    if seam and (len(loops)!=1 or bottom or top):
        invalid+=1
    kind='broken' if invalid or any(n>2 for n in incidence.values()) else 'open_arc' if seam else 'tube' if bottom and top else 'cup' if top else 'open_bottom' if bottom else 'closed'
    return dict(kind=kind,closed_start=not bottom and not seam,closed_end=not top and not seam,
                boundary_edges=len(boundary),boundary_loops=len(loops),invalid_loops=invalid)


def open_section_metrics(segments):
    """Recover an actual open intersection chain without bridging its missing arc."""
    graph=defaultdict(set)
    for a,b in segments:
        a=tuple(round(x,6) for x in a);b=tuple(round(x,6) for x in b)
        if a!=b:
            graph[a].add(b);graph[b].add(a)
    ends=[p for p,neighbors in graph.items() if len(neighbors)==1]
    if len(ends)!=2 or any(len(n)>2 for n in graph.values()):
        return None
    ordered=[ends[0]];previous=None
    while True:
        following=[p for p in graph[ordered[-1]] if p!=previous]
        if not following: break
        previous=ordered[-1];ordered.append(following[0])
        if len(ordered)>len(graph): return None
    if len(ordered)!=len(graph): return None
    length=sum(math.dist(a,b) for a,b in zip(ordered,ordered[1:]))
    # Circumcircle through endpoints and a farthest point estimates the arc's
    # centre; an ellipse/non-circular open strip remains an approximation.
    a,b=ordered[0],ordered[-1]
    c=max(ordered,key=lambda p:math.dist(p,a)+math.dist(p,b))
    determinant=2*(a[0]*(b[1]-c[1])+b[0]*(c[1]-a[1])+c[0]*(a[1]-b[1]))
    if abs(determinant)<1e-9: return None
    aa=sum(x*x for x in a);bb=sum(x*x for x in b);cc=sum(x*x for x in c)
    center=((aa*(b[1]-c[1])+bb*(c[1]-a[1])+cc*(a[1]-b[1]))/determinant,
            (aa*(c[0]-b[0])+bb*(a[0]-c[0])+cc*(b[0]-a[0]))/determinant)
    radius=math.dist(center,a)
    return dict(perimeter_cm=length,open_arc_span_rad=length/max(1e-9,radius),arc_center=center)
