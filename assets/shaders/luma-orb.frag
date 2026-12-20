#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    float energy;
    float thinking;
    vec4 accent;
    vec4 secondary;
    vec4 highlight;
};

void main() {
    vec2 p=(qt_TexCoord0-.5)*2.;
    float t=phase;
    vec2 v=p/(.556+.012*sin(t*2.)+.039*energy);
    float r=length(v);
    float aa=max(fwidth(r),.001);
    float glass=1.-smoothstep(1.-aa*.6,1.+aa*.6,r);
    vec2 axis=vec2(cos(t),sin(t));
    float light=dot(v,axis);
    vec3 tint=mix(accent.rgb,secondary.rgb,.5+.5*light);
    vec3 silver=mix(vec3(1.),highlight.rgb,.22);
    float halo=.078*exp(-abs(r-1.)*3.8)*(1.-smoothstep(.72,1.,length(p)));
    vec3 body=vec3(.032,.034,.043)+tint*.014;
    body+=vec3(.062,.064,.072)*smoothstep(-.75,.85,v.y);
    float rim=exp(-abs(1.-r)/(.013+.34*aa));
    float arc=pow(abs(dot(v,vec2(.82,.57))),4.);
    float fresnel=exp(-abs(1.-r)*15.);
    body+=mix(tint,silver,.62)*(.17+.73*arc+.12*light)*(rim+fresnel*.38);

    // A narrow caustic refracts through the center. Keep the two ends attached to the glass.
    float x=v.x;
    float lift=1.-x*x;
    float drift=.018*sin(t*2.)+.014*sin(t*3.+x);
    float wave=.76*sin(x*3.8-2.*t)+.24*sin(x*6.3+3.*t);
    float y=v.y-.06*x-lift*(drift+(.01+energy*.29+thinking*.05)*wave);
    float focus=exp(-5.2*x*x);
    float span=.027+(.046+.045*energy)*focus;
    float core=exp(-pow(abs(y)/span,2.));
    float scatter=exp(-abs(y)*9.);
    float haze=exp(-abs(y)*3.7);
    vec3 edge=mix(tint,silver,.26);
    body+=edge*(haze*.18+scatter*(.24+energy*.24));
    body+=silver*(scatter*(.22+.38*focus)+core*(.21+1.04*focus+.23*energy));
    body+=edge*(.38+energy*.24)*exp(-abs(1.-r)*13.-abs(y)*7.);
    fragColor=vec4(mix(tint*halo,min(body,vec3(1.)),glass),mix(halo,1.,glass))*qt_Opacity;
}
