#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#define SW 48
#define SH 27
static uint16_t *frame;
static int width, height;
static float field[3][SH][SW];
static float *intermediate;

static void apply(uint16_t *plane, int w, int h, int c) {
    int lo[w], hi[w];
    float alpha[w];
    for (int x=0;x<w;x++) {
        float col=fminf(SW-1,fmaxf(0,((x+.5f)*SW)/w-.5f));
        lo[x]=(int)col;
        hi[x]=lo[x]+(lo[x]<SW-1);
        alpha[x]=col-lo[x];
    }
    for (int row=0;row<SH;row++)
        for (int x=0;x<w;x++) {
            float left=field[c][row][lo[x]],right=field[c][row][hi[x]];
            intermediate[row*w+x]=left+(right-left)*alpha[x];
        }
    const int ceiling=c ? 960 : 940;
    for (int y=0;y<h;y++) {
        float row=fminf(SH-1,fmaxf(0,((y+.5f)*SH)/h-.5f));
        int top=(int)row, bottom=top+(top<SH-1);
        float weight=row-top;
        float *a=intermediate+top*w,*b=intermediate+bottom*w;
        uint16_t *p=plane+y*w;
        for (int x=0;x<w;x++) {
            int src=p[x], low=src<64?src:64, high=src>ceiling?src:ceiling;
            int v=(int)(src+.5f-(a[x]+(b[x]-a[x])*weight));
            p[x]=v<low?low:(v>high?high:v);
        }
    }
}
int main(int argc,char **argv) {
    if(argc!=5) return 1;
    width=atoi(argv[2]);
    height=atoi(argv[3]);
    int count=atoi(argv[4]);
    if(width<2 || height<2 || width>16384 || height>16384 || width%2 || height%2 || count<1) return 1;
    size_t pixels=(size_t)width*height;
    size_t bytes=pixels*3;
    frame=malloc(bytes);
    intermediate=malloc((size_t)SH*width*sizeof(*intermediate));
    if(!frame || !intermediate) return 2;
    FILE *maps=fopen(argv[1],"rb");
    if(!maps) return 2;
    for(int f=0;f<count;f++) {
        if(fread(field,1,sizeof(field),maps)!=sizeof(field) ||
           fread(frame,1,bytes,stdin)!=bytes) return 3;
        apply(frame, width, height, 0);
        apply(frame+pixels, width/2, height/2, 1);
        apply(frame+pixels*5/4, width/2, height/2, 2);
        if(fwrite(frame,1,bytes,stdout)!=bytes) return 4;
    }
    return (fflush(stdout)!=0 || fgetc(stdin)!=EOF);
}
