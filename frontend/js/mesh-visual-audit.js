// Count rendered foundation yarn, not constraint chords or surface triangles.
export function countFoundationYarn(mesh) {
  const ids=mesh.logicalRoundVertexIds?.[0] || [];
  const foundation=mesh.foundationVertices;
  let count=0;
  for(const pairs of [mesh.ringPairs,mesh.postPairs]) {
    for(let i=0;i<(pairs?.length||0);i+=2) {
      const x=pairs[i], y=pairs[i+1];
      if(foundation?.[x] || foundation?.[y]) {count++;continue;}
      // Old SDK: detect any actual cross-links inside the perimeter. Adjacent
      // perimeter stitches, oval constraints and cap triangles do not count.
      const a=ids.indexOf(x), b=ids.indexOf(y);
      if(a>=0 && b>=0 && a!==b && Math.abs(a-b)!==1 && Math.abs(a-b)!==ids.length-1) count++;
    }
  }
  return count;
}
