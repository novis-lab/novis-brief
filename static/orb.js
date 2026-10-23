/* A small real-time WebGL sphere. No video, remote library, texture or telemetry. */
window.NovisOrb={
 mount(canvas){
  if(!canvas)return;
  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false});
  if(!gl){canvas.classList.add('orb-fallback');return;}
  const vs='attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const fs=`precision mediump float;
  uniform float t;uniform vec2 pointer;varying vec2 uv;
  void main(){
    vec2 st=(gl_FragCoord.xy/vec2(480.,480.)-.5)*2.;
    st+=pointer*.05;float r=length(st);if(r>.88){gl_FragColor=vec4(0.);return;}
    vec3 n=normalize(vec3(st,sqrt(max(0.,.7744-dot(st,st)))));
    float wave=sin(n.x*6.+sin(n.y*5.+t*.3)+n.z*3.-t*.2);
    float wave2=sin(n.y*8.+n.x*4.-t*.4);
    vec3 pine=vec3(.11,.31,.25),sage=vec3(.56,.69,.56),ivory=vec3(.96,.94,.86);
    float a=smoothstep(-.6,.8,wave*.7+wave2*.3);
    vec3 col=mix(pine,sage,a);col=mix(col,ivory,smoothstep(.25,.95,n.y*.45-n.x*.48+wave*.3));
    float light=max(0.,dot(n,normalize(vec3(-.65,.7,1.))));
    col*=.64+.42*light;float spec=pow(max(0.,dot(reflect(-normalize(vec3(-.6,.8,1.)),n),vec3(0.,0.,1.))),28.);
    col+=spec*.55;float rim=pow(1.-n.z,3.);col=mix(col,ivory,rim*.5);
    float alpha=1.-smoothstep(.862,.88,r);gl_FragColor=vec4(col,alpha);
  }`;
  function shader(type,src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);return null;}return s;}
  const vert=shader(gl.VERTEX_SHADER,vs),frag=shader(gl.FRAGMENT_SHADER,fs);
  if(!vert||!frag){canvas.classList.add('orb-fallback');return;}
  const program=gl.createProgram();gl.attachShader(program,vert);gl.attachShader(program,frag);gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)){canvas.classList.add('orb-fallback');return;}
  canvas.width=480;canvas.height=480;gl.viewport(0,0,480,480);gl.useProgram(program);
  const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,-1,1,1,-1,1,1]),gl.STATIC_DRAW);
  const p=gl.getAttribLocation(program,'p');gl.enableVertexAttribArray(p);gl.vertexAttribPointer(p,2,gl.FLOAT,false,0,0);
  const time=gl.getUniformLocation(program,'t'),mouse=gl.getUniformLocation(program,'pointer');let xy=[0,0],frame;
  canvas.addEventListener('pointermove',e=>{const r=canvas.getBoundingClientRect();xy=[(e.clientX-r.left)/r.width-.5,.5-(e.clientY-r.top)/r.height];});
  canvas.addEventListener('pointerleave',()=>xy=[0,0]);
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const start=performance.now();function draw(now){
    if(!canvas.isConnected){gl.deleteBuffer(buffer);gl.deleteProgram(program);gl.deleteShader(vert);gl.deleteShader(frag);return;}
    if(!document.hidden){gl.uniform1f(time,(now-start)/1000);gl.uniform2f(mouse,...xy);gl.drawArrays(gl.TRIANGLES,0,6);}
    if(!reduced)frame=requestAnimationFrame(draw);
  }draw(start);
 }
};
