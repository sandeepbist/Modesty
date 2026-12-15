#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 extent;
    vec4 shapeA;
    vec4 shapeB;
    vec4 shapeC;
    vec3 radii;
    vec3 alphas;
    vec4 fillColor;
    vec4 edgeColor;
    float shadowEnabled;
    float mergeProgress;
};
float distanceTo(vec2 p, vec4 box, float radius) {
    vec2 halfSize = box.zw * .5;
    float r = min(radius, min(halfSize.x, halfSize.y));
    vec2 q = abs(p - box.xy - halfSize) - halfSize + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

float pairDistance(vec2 p, vec4 a, vec4 b, float ra, float rb, float da, float db) {
    vec4 delta=vec4(a.xy-b.xy,(b.xy+b.zw)-(a.xy+a.zw));
    float exposure=max(0.0,min(max(max(delta.x,delta.y),max(delta.z,delta.w)),max(max(-delta.x,-delta.y),max(-delta.z,-delta.w))));
    float k=min(ra,rb)*1.6*smoothstep(0.0,min(ra,rb)*.5,exposure)*smoothstep(0.0,.18,mergeProgress);
    vec2 lo=min(a.xy,b.xy), hi=max(a.xy+a.zw,b.xy+b.zw);
    vec2 room=max(vec2(da,db)-distanceTo(p,vec4(lo,hi-lo),min(ra,rb)),vec2(0.0));
    float limit=room.x+room.y+2.0*sqrt(room.x*room.y);
    k*=limit/max(k+limit,.0001);
    float h=max(k-abs(da-db),0.0)/max(k,.0001);
    return min(da,db)-k*h*h*.25;
}
vec2 field(vec2 p, float aa, bool shadow) {
    vec3 d=vec3(distanceTo(p,shapeA,radii.x),distanceTo(p,shapeB,radii.y),distanceTo(p,shapeC,radii.z));
    vec3 outside=max(d,0.0);
    vec3 fill=shadow?exp(-outside*outside/32.0)*alphas:(1.0-smoothstep(vec3(-aa),vec3(aa),d))*alphas;
    vec3 inset=shadow?vec3(0.0):(1.0-smoothstep(vec3(-aa),vec3(aa),d+1.0))*alphas;
    // Separate pills and a fully merged dock have no bridges to draw.
    if (mergeProgress>0.0 && !(shapeA==shapeB && shapeB==shapeC)) {
        vec3 pairs=vec3(pairDistance(p,shapeA,shapeB,radii.x,radii.y,d.x,d.y),
                        pairDistance(p,shapeA,shapeC,radii.x,radii.z,d.x,d.z),
                        pairDistance(p,shapeB,shapeC,radii.y,radii.z,d.y,d.z));
        vec3 pairAlpha=min(alphas.xxy,alphas.yzz);
        outside=max(pairs,0.0);
        fill=max(fill,(shadow?exp(-outside*outside/32.0):1.0-smoothstep(vec3(-aa),vec3(aa),pairs))*pairAlpha);
        if (!shadow) inset=max(inset,(1.0-smoothstep(vec3(-aa),vec3(aa),pairs+1.0))*pairAlpha);
    }
    return vec2(max(fill.x,max(fill.y,fill.z)),max(inset.x,max(inset.y,inset.z)));
}
void main() {
    vec2 p=qt_TexCoord0*extent;
    float aa=max(.45,fwidth(p.x)*.65);
    vec2 surface=field(p,aa,false);
    float coverage=surface.x, edge=max(0.0,coverage-surface.y);
    float shadow=shadowEnabled>0.0?field(p-vec2(0,3),aa,true).x*.22:0.0;
    float alpha=coverage*fillColor.a+edge*edgeColor.a*(1.0-fillColor.a);
    vec3 rgb=fillColor.rgb*coverage*fillColor.a;
    rgb=mix(rgb,edgeColor.rgb*coverage,edge*edgeColor.a);
    fragColor=vec4(rgb,alpha+shadow*(1.0-alpha))*qt_Opacity;
}
