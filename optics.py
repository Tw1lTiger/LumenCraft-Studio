"""Screen-space lens pass for the editor's HDR framebuffer."""
import moderngl as gl
import film

VERTEX='''#version 330
out vec2 uv;
void main(){
    uv=vec2(gl_VertexID==1?2.:0.,gl_VertexID==2?2.:0.);
    gl_Position=vec4(2.*uv-1.,0.,1.);
}'''

FRAGMENT='''#version 330
uniform sampler2D imageBuffer,depthBuffer;
uniform vec4 lens;
uniform float split,screenBlur,seconds;
uniform vec4 filmSettings;
in vec2 uv;
out vec4 color;
float distanceAt(vec2 p){
    // Inverse of View.matrix's perspective projection.
    return .020001/(1.00005-(2.*texture(depthBuffer,p).r-1.));
}
float blurAt(float d){return min(14.,max(screenBlur,lens.w*abs(1.-lens.z/d)));}
'''+film.GLSL+'''
void main(){
    vec2 px=1./vec2(textureSize(imageBuffer,0));
    vec2 coord=uv;
    if(uv.x>=split && filmSettings.x>0.)
        coord.x+=.035*lcTear(gl_FragCoord.y,seconds,filmSettings.x);
    vec3 center=texture(imageBuffer,coord).rgb;
    color=vec4(center,1.);
    if(uv.x<split)return;
    float d=distanceAt(coord),radius=blurAt(d);
    vec3 accum=center,glow=vec3(0.);
    float weight=1.;
    vec2 dir=vec2(1.,0.);
    if(radius>.35 || lens.x>0.)for(int i=0;i<28;i++){
        float t=(float(i)+.5)/28.;
        dir=mat2(-.73737,.67549,-.67549,-.73737)*dir;
        if(radius>.35){
            vec2 q=coord+dir*sqrt(t)*radius*px;
            float z=distanceAt(q);
            float w=z<d*.95?smoothstep(.0,radius,blurAt(z)):1.;
            if(q.x>=split){accum+=w*texture(imageBuffer,q).rgb;weight+=w;}
        }
        if(lens.x>0.){
            vec2 q=coord+dir*px*(1.+t*t*22.);
            vec3 c=texture(imageBuffer,q).rgb;
            float peak=max(max(c.r,c.g),c.b);
            if(q.x>=split && distanceAt(q)<390.)
                glow+=c*max(0.,peak-lens.y)/max(.001,peak);
        }
    }
    color.rgb=lcFilm(accum/weight+lens.x*glow/28.,gl_FragCoord.xy,seconds,filmSettings);
}'''


class Lens:
    def __init__(self,ctx):
        self.ctx=ctx
        self.shader=ctx.program(vertex_shader=VERTEX,fragment_shader=FRAGMENT)
        self.shader['imageBuffer'].value=3
        self.shader['depthBuffer'].value=4
        self.vao=ctx.vertex_array(self.shader,[])
        self.target=None

    def begin(self,size):
        if self.target is None or self.target.size!=size:
            if self.target:
                for obj in (self.target,self.color,self.depth):obj.release()
            self.color=self.ctx.texture(size,4,dtype='f2')
            self.depth=self.ctx.depth_texture(size)
            self.depth.compare_func=''
            self.depth.filter=gl.NEAREST,gl.NEAREST
            for tex in (self.color,self.depth):tex.repeat_x=tex.repeat_y=False
            self.target=self.ctx.framebuffer([self.color],self.depth)
        self.target.use()

    def finish(self,fbo,project,split,seconds):
        fbo.use()
        self.ctx.disable(gl.DEPTH_TEST)
        self.color.use(3)
        self.depth.use(4)
        self.shader['lens'].value=tuple(project[k] for k in ('bloom','threshold','focus','aperture'))
        self.shader['split'].value=split/100
        self.shader['screenBlur'].value=project['screen_blur']
        self.shader['seconds'].value=seconds
        self.shader['filmSettings'].value=tuple(project[k] for k in ('glitch','flakes','flake_size','fall_speed'))
        self.vao.render(vertices=3)
