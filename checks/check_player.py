#!/usr/bin/env python3
"""Runs a mini-MPEG 2 import file in a headless, silent Chrome with a fake clock and compares every picture the shader builds with the ones the
converter expected, number by number (12 bits each) (its MINIMPEG_CHECK file).   python3 check_player.py CLIP.json CHECK.npz OUTDIR [--size 640x360] [--first 0] [--loops 1] [--gl metal]"""
import argparse, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading
import numpy as np
from PIL import Image
ap = argparse.ArgumentParser(); ap.add_argument('json'); ap.add_argument('npz'); ap.add_argument('out'); ap.add_argument('--size', default='640x360'); ap.add_argument('--first', type=int, default=0)
ap.add_argument('--loops', type=float, default=1.); ap.add_argument('--hz', type=float, default=60.); ap.add_argument('--gl', default='metal'); ap.add_argument('--shots', default='0,10,20'); ap.add_argument('--wait', type=float, default=100); ap.add_argument('--timing', action='store_true'); o = ap.parse_args()
if o.gl != 'swiftshader' and 'audio-playing' in subprocess.run(['pmset', '-g', 'assertions'], capture_output=True, text=True).stdout: o.gl = 'swiftshader'; print('sound is playing: on the CPU, not on the graphics card')
J = json.load(open(o.json)); N = np.load(o.npz); W, H = map(int, o.size.split('x')); os.makedirs(o.out, exist_ok=True)
PAGE = r'''<!doctype html><meta charset=utf-8><script>
const J=%s, W=%d, H=%d, FIRST=%d, COUNT=%d, GX=%d, GY=%d, SW=%d, SH=%d, HZ=%f, LOOPS=%f, SHOTS=%s, TIMING=%s, READY=%s;
const HEAD='#version 300 es\n#ifdef GL_ES\nprecision highp float;\nprecision highp int;\nprecision mediump sampler3D;\n#endif\nuniform vec3 iResolution;uniform float iTime;uniform float iTimeDelta;uniform int iFrame;uniform vec4 iMouse;uniform sampler2D iChannel0,iChannel1,iChannel2,iChannel3;out vec4 _o;void mainImage(out vec4 c,in vec2 f);void main(){vec4 c=vec4(1e20);mainImage(c,gl_FragCoord.xy);_o=c;}\n#line 1\n';
const post=(p,b)=>fetch(p,{method:'POST',body:b});
(async()=>{try{
 const cv=document.createElement('canvas');cv.width=W;cv.height=H;const gl=cv.getContext('webgl2',{antialias:false,preserveDrawingBuffer:true});gl.getExtension('EXT_color_buffer_float');
 const dbg=gl.getExtension('WEBGL_debug_renderer_info');const R={gpu:gl.getParameter(dbg?dbg.UNMASKED_RENDERER_WEBGL:gl.RENDERER),compile:{}};
 const ids={'4dXGR8':0,'XsXGR8':1,'4sXGR8':2,'XdfGR8':3};
 const vs='#version 300 es\nin vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
 const vb=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,vb);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
 const P=[],skip=[];for(const p of J.renderpass){if(READY[p.name]){skip.push(p);continue;}const t0=performance.now(),v=gl.createShader(gl.VERTEX_SHADER),f=gl.createShader(gl.FRAGMENT_SHADER);gl.shaderSource(v,vs);gl.shaderSource(f,HEAD+p.code);gl.compileShader(v);gl.compileShader(f);const g=gl.createProgram();gl.attachShader(g,v);gl.attachShader(g,f);gl.bindAttribLocation(g,0,'p');gl.linkProgram(g);
  if(!gl.getProgramParameter(g,gl.LINK_STATUS)) throw p.name+': '+gl.getShaderInfoLog(f)+gl.getProgramInfoLog(g);
  R.compile[p.name]=Math.round(performance.now()-t0);post('/log',p.name+' compiled after '+R.compile[p.name]+' ms');P.push({p,g,k:p.type=='image'?9:ids[p.outputs[0].id]});}
 P.sort((a,b)=>a.k-b.k);
 const mk=()=>{const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA32F,W,H,0,gl.RGBA,gl.FLOAT,null);for(const q of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,q,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);const b=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,b);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);return{t,b}};
 const B={};for(const q of P)if(q.k<9)B[q.k]=[mk(),mk()];for(const p of skip){const k=ids[p.outputs[0].id],z=new Float32Array(W*H*4),d=READY[p.name],i=B[k]=[mk(),mk()];for(let t=0;t<d.length/4;t++)for(let c=0;c<4;c++)z[((t>>7)*W+(t&127))*4+c]=d[4*t+c];for(const q of i){gl.bindTexture(gl.TEXTURE_2D,q.t);gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,W,H,gl.RGBA,gl.FLOAT,z);}}
 const play=Math.max(...Object.keys(B).map(Number));
 const px=new Float32Array(16),buf=new Float32Array(SW*SH*4);let show=-1,frame=FIRST,t=FIRST/HZ,made=0,log=[],times=[],held=Array(8).fill(-1);
 const draw=()=>{for(const q of P){gl.useProgram(q.g);const u=n=>gl.getUniformLocation(q.g,n);gl.uniform3f(u('iResolution'),W,H,1);gl.uniform1f(u('iTime'),t);gl.uniform1f(u('iTimeDelta'),1/HZ);gl.uniform1i(u('iFrame'),frame);gl.uniform4f(u('iMouse'),0,0,0,0);
   for(let c=0;c<4;c++){gl.activeTexture(gl.TEXTURE0+c);const n=q.p.inputs.find(z=>z.channel==c);gl.bindTexture(gl.TEXTURE_2D,n?B[ids[n.id]][0].t:null);gl.uniform1i(u('iChannel'+c),c);}
   gl.bindFramebuffer(gl.FRAMEBUFFER,q.k<9?B[q.k][1].b:null);gl.viewport(0,0,W,H);gl.drawArrays(gl.TRIANGLES,0,3);if(q.k<9)B[q.k].reverse();}
  frame++;t+=1/HZ;};
 const want=Math.round(COUNT*LOOPS);
 for(let n=0;n<100000&&show<want-1;n++){const t0=performance.now(),now=t;draw();gl.bindFramebuffer(gl.FRAMEBUFFER,B[play][0].b);gl.readPixels(0,GY*SH,4,1,gl.RGBA,gl.FLOAT,px);const dt=performance.now()-t0;times.push([px[1],dt]);if(n<8)post('/log','frame '+n+' '+Math.round(dt)+' ms');if(px[3]==0)continue;
  for(let i=0;i<8;i++){const h=px[8+i];if(h!=held[i]){held[i]=h;if(h>=0&&!TIMING){gl.readPixels((i%%GX)*SW,Math.floor(i/GX)*SH,SW,SH,gl.RGBA,gl.FLOAT,buf);await post('/pic?n='+h,buf.slice().buffer);}}}
  if(px[4]!=show){show=px[4];log.push([show,+now.toFixed(4),held.includes(show)?1:0]);if(!TIMING&&SHOTS.includes(show)){const b=await new Promise(r=>cv.toBlob(r,'image/png'));await post('/shot?n='+show,b);}}}
 R.times=times;R.log=log;R.err=gl.getError();await post('/done',JSON.stringify(R));
}catch(e){await post('/done',JSON.stringify({error:''+e}));}})();
</script>'''
n, h, w = N['img'].shape[:3]; grid = [int(x) for x in re.search(r'MPG_GRID = ivec2\((\d+), (\d+)\)', J['renderpass'][0]['code']).groups()]; SW, SH = w // 4, h * 3 // 4
ready = {}
if o.gl == 'swiftshader':                                    # it chokes on the big tables: read them here, from the import file's own code
    for q in J['renderpass']:
        if 'int t = p.x + 128*p.y;' not in q['code']: continue
        v = np.array([[int(x) for x in m.split(',')] for t in re.findall(r'const ivec4 MPG\d+\[\d+\] = ivec4\[\]\((.*?)\);', q['code'], re.S) for m in re.findall(r'ivec4\(([^)]*)\)', t)], '>i4').tobytes()
        t, mark = map(int, re.search(r't == (\d+) \? (\d+)\.', q['code']).groups()); v = np.frombuffer(v[:12 * t], np.uint8).reshape(-1, 3).astype(int); ready[q['name']] = (v[:, 0] << 16 | v[:, 1] << 8 | v[:, 2]).tolist() + [mark, 0, 0, 0]
page = PAGE % (json.dumps(J), W, H, o.first, n, *grid, SW, SH, o.hz, o.loops, json.dumps([int(x) for x in o.shots.split(',')]), 'true' if o.timing else 'false', json.dumps(ready))
end = threading.Event(); res = {}; bad = []
class S(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_GET(s): b = page.encode() if s.path == '/' else b''; s.send_response(200); s.send_header('Content-Type', 'text/html; charset=utf-8'); s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_POST(s):
        d = s.rfile.read(int(s.headers['Content-Length'])); s.send_response(200); s.send_header('Content-Length', '0'); s.end_headers(); q = dict(x.split('=') for x in s.path.partition('?')[2].split('&') if x)
        if s.path.startswith('/pic'):
            v = np.frombuffer(d, np.float32).reshape(SH, SW, 4).astype(int); v = np.stack([v & 4095, v >> 12], 1).reshape(2 * SH, 4 * SW); g = [v[:h], v[h:, :w // 2], v[h:, w // 2:]]; k = int(q['n']); m = k % n
            e = [np.abs(a - N['p%d' % i][m]) for i, a in enumerate(g)]; bad.append((k, max(int(x.max()) for x in e), sum(int((x > 0).sum()) for x in e) / v.size))
        elif s.path == '/log': print('   ', d.decode(), flush=True)
        elif s.path.startswith('/shot'): open(os.path.join(o.out, 'shot_%s.png' % q['n']), 'wb').write(d)
        else: res['done'] = json.loads(d); end.set()
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), S); threading.Thread(target=srv.serve_forever, daemon=True).start(); prof = tempfile.mkdtemp(prefix='mmpg_')
p = subprocess.Popen(['nice', '-n', '19', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '--headless=new', '--use-mock-keychain', '--mute-audio', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--use-angle=' + o.gl] + (['--enable-unsafe-swiftshader'] if 'swift' in o.gl else []) + ['--user-data-dir=' + prof, 'http://127.0.0.1:%d/' % srv.server_port], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ok = end.wait(o.wait); p.terminate(); p.wait(10); shutil.rmtree(prof, ignore_errors=True)
if not ok: sys.exit('no answer in %d s (pictures so far: %d)' % (o.wait, len(bad)))
R = res['done']
if 'error' in R: sys.exit(R['error'][:3000])
t = np.array(R['times']); L = R['log']; print(R['gpu']); print('compile ms', R['compile'], ' gl error', R['err'])
gap = np.diff([x[1] for x in L[1:]]); print('shown: %d pictures, one after the other: %s, all there when shown: %s; %.3f s apart (%.3f ... %.3f), should be %.3f' % (len(L), [x[0] for x in L] == list(range(len(L))), all(x[2] for x in L), gap.mean(), gap.min(), gap.max(), 1 / N['fps']))
if o.timing: print('ms a frame, %s: decoding: middle %.1f, most %.1f; smoothing or waiting: middle %.1f' % (o.size, np.median(t[t[:, 0] == 1, 1]), t[t[:, 0] == 1, 1].max(), np.median(t[t[:, 0] == 0, 1])))
else:
    b = np.array([x[1:] for x in bad]); print('%d pictures decoded; largest difference from the converter\'s: %d of 4096 (= %.2f of 255); numbers that differ: %.4f %%; every picture seen: %s' % (len(b), b[:, 0].max(), b[:, 0].max() / 4.016, 100 * b[:, 1].mean(), {x[0] % n for x in bad} == set(range(n)))); print('worst pictures', sorted(bad, key=lambda x: -x[1])[:5])
