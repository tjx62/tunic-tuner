const zlib=require('zlib'),fs=require('fs');
exports.decode=function(f){
 const b=fs.readFileSync(f);let p=8,w,h,bd,ct,plte,trns,idat=[];
 while(p<b.length){const l=b.readUInt32BE(p),t=b.toString('ascii',p+4,p+8),d=b.slice(p+8,p+8+l);p+=12+l;
  if(t==='IHDR'){w=d.readUInt32BE(0);h=d.readUInt32BE(4);bd=d[8];ct=d[9];}
  else if(t==='PLTE')plte=d;else if(t==='tRNS')trns=d;else if(t==='IDAT')idat.push(d);}
 const raw=zlib.inflateSync(Buffer.concat(idat));
 const ch={0:1,2:3,3:1,4:2,6:4}[ct],bpp=Math.max(1,ch*bd/8),stride=Math.ceil(w*ch*bd/8);
 const out=Buffer.alloc(stride*h);let prev=Buffer.alloc(stride);
 for(let y=0;y<h;y++){const ft=raw[y*(stride+1)];const line=raw.slice(y*(stride+1)+1,(y+1)*(stride+1));const cur=out.slice(y*stride,(y+1)*stride);
  for(let x=0;x<stride;x++){const a=x>=bpp?cur[x-bpp]:0,u=prev[x],c=x>=bpp?prev[x-bpp]:0;let v=line[x];
   if(ft===1)v+=a;else if(ft===2)v+=u;else if(ft===3)v+=(a+u)>>1;else if(ft===4){const pp=a+u-c,pa=Math.abs(pp-a),pb=Math.abs(pp-u),pc=Math.abs(pp-c);v+=(pa<=pb&&pa<=pc)?a:(pb<=pc?u:c);}
   cur[x]=v&255;}
  prev=cur;}
 const px=Buffer.alloc(w*h*4);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){let r,g,bl,a=255;const o=y*stride;
  if(ct===3){let i;if(bd===8)i=out[o+x];else{const per=8/bd;i=(out[o+Math.floor(x/per)]>>(8-bd-(x%per)*bd))&((1<<bd)-1);}
   r=plte[i*3];g=plte[i*3+1];bl=plte[i*3+2];if(trns&&i<trns.length)a=trns[i];}
  else if(ct===6){const k=o+x*4;r=out[k];g=out[k+1];bl=out[k+2];a=out[k+3];}
  else if(ct===2){const k=o+x*3;r=out[k];g=out[k+1];bl=out[k+2];}
  else if(ct===0){r=g=bl=out[o+x];}else if(ct===4){r=g=bl=out[o+x*2];a=out[o+x*2+1];}
  const q=(y*w+x)*4;px[q]=r;px[q+1]=g;px[q+2]=bl;px[q+3]=a;}
 return {w,h,px,ct,bd};
};
