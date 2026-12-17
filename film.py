"""Screen-space effects shared by the HDR preview and the vanilla end-of-frame pass."""
GLSL='''
float lcRand(vec2 cell){
    vec3 h=fract(vec3(cell.xyx)*vec3(.1031,.103,.0973));
    h+=dot(h,h.yzx+33.33);
    return fract((h.x+h.y)*h.z);
}
float lcTear(float y,float seconds,float amount){
    float band=lcRand(vec2(floor(y/13.),floor(seconds*14.)));
    return smoothstep(.96-.38*amount,1.,band)*amount;
}
vec3 lcFilm(vec3 col,vec2 pixel,float seconds,vec4 fx){
    if(fx.x>0.){
        float tear=lcTear(pixel.y,seconds,fx.x);
        vec3 shifted=col.gbr+vec3(.24,-.12,.13)*sin(pixel.y*1.65);
        col=mix(col,shifted,tear);
        col+=vec3(.28,-.16,.2)*tear*step(.45,lcRand(vec2(floor(pixel.x/71.),floor(seconds*14.))));
    }
    if(fx.y>0.){
        for(int layer=0;layer<2;layer++){
            float k=float(layer),pitch=68.+k*47.;
            vec2 q=pixel/pitch+vec2(.12*sin(seconds*.63+k),seconds*fx.w*(.36+.17*k));
            vec2 id=floor(q);
            vec2 center=.2+.6*vec2(lcRand(id+12.),lcRand(id+71.));
            float radius=fx.z*(.55+.45*k);
            float disk=1.-smoothstep(radius*.55,radius+.65,length(fract(q)-center)*pitch);
            col=mix(col,vec3(.69),disk*step(lcRand(id+39.),fx.y)*(.42+.22*k));
        }
    }
    return col;
}
'''
