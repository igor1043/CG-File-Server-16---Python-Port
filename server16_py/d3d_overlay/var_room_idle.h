#pragma once
#include <DirectXPackedVector.h>
#include <cmath>

namespace var_feed {
class SeatedIdle {
    struct Weight {uint32_t vertex,actor;float chest,head;};
    struct Point {float x,y,z;};
    uint32_t indices=0,vertices=0;
    std::vector<Point> heads;
    std::vector<Weight> weights;
    std::vector<uint8_t> base;
    ComPtr<ID3D11Buffer> source,animated;
    UINT stride=0,offset=0;
    uint64_t next=0;
    bool buffer(ID3D11DeviceContext* ctx,ID3D11Buffer* original,UINT row,UINT start){
        if(source.Get()==original&&animated&&stride==row&&offset==start)return true;
        source.Reset();animated.Reset();base.clear();
        D3D11_BUFFER_DESC desc{};original->GetDesc(&desc);
        if(row!=20||desc.ByteWidth>8*1024*1024||start>desc.ByteWidth||
           vertices>(desc.ByteWidth-start)/row)return false;
        ComPtr<ID3D11Device> dev;ctx->GetDevice(&dev);
        auto read=desc;read.Usage=D3D11_USAGE_STAGING;read.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
        read.BindFlags=read.MiscFlags=read.StructureByteStride=0;
        ComPtr<ID3D11Buffer> staging;
        if(FAILED(dev->CreateBuffer(&read,nullptr,&staging)))return false;
        ctx->CopyResource(staging.Get(),original);
        D3D11_MAPPED_SUBRESOURCE map{};
        if(FAILED(ctx->Map(staging.Get(),0,D3D11_MAP_READ,0,&map)))return false;
        try{base.assign(static_cast<uint8_t*>(map.pData),static_cast<uint8_t*>(map.pData)+desc.ByteWidth);}
        catch(...){ctx->Unmap(staging.Get(),0);return false;}
        ctx->Unmap(staging.Get(),0);
        desc.Usage=D3D11_USAGE_DYNAMIC;desc.CPUAccessFlags=D3D11_CPU_ACCESS_WRITE;
        desc.BindFlags=D3D11_BIND_VERTEX_BUFFER;desc.MiscFlags=desc.StructureByteStride=0;
        if(FAILED(dev->CreateBuffer(&desc,nullptr,&animated))){base.clear();return false;}
        source=original;stride=row;offset=start;next=0;return true;
    }
    bool update(ID3D11DeviceContext* ctx){
        using namespace DirectX::PackedVector;
        const auto now=GetTickCount64();if(now<next)return true;
        D3D11_MAPPED_SUBRESOURCE map{};
        if(FAILED(ctx->Map(animated.Get(),0,D3D11_MAP_WRITE_DISCARD,0,&map)))return false;
        memcpy(map.pData,base.data(),base.size());
        const float seconds=static_cast<float>(now%120000)/1000.f;
        for(const auto& weight:weights){
            const float time=seconds+static_cast<float>(weight.actor)*2.17f;
            const float yaw=.055f*std::sin(time*.56f),c=std::cos(yaw),s=std::sin(yaw);
            const auto& pivot=heads[weight.actor];
            auto* row=static_cast<uint8_t*>(map.pData)+offset+size_t(weight.vertex)*stride;
            auto* half=reinterpret_cast<HALF*>(row);
            const float x=XMConvertHalfToFloat(half[0]),y=XMConvertHalfToFloat(half[1]),z=XMConvertHalfToFloat(half[2]);
            const float dx=x-pivot.x,dz=z-pivot.z;
            const float breathing=.48f*std::sin(time*1.33f)*weight.chest;
            half[0]=XMConvertFloatToHalf(x+weight.head*((c-1)*dx+s*dz)+.24f*std::sin(time*.71f)*weight.chest);
            half[1]=XMConvertFloatToHalf(y+breathing);
            half[2]=XMConvertFloatToHalf(z+weight.head*(-s*dx+(c-1)*dz));
        }
        ctx->Unmap(animated.Get(),0);
        next=now+40;return true;
    }
public:
    bool prepare(ID3D11DeviceContext* ctx,ID3D11Buffer* vertices){
        return vertices&&buffer(ctx,vertices,20,0)&&update(ctx);
    }
    bool load(const wchar_t* path){
        FILE* file=nullptr;if(_wfopen_s(&file,path,L"rb")||!file)return false;
        char magic[8]{};uint32_t count=0,actors=0;
        bool valid=fread(magic,1,8,file)==8&&!memcmp(magic,"VARIDL01",8)&&
            fread(&indices,4,1,file)==1&&fread(&vertices,4,1,file)==1&&
            fread(&actors,4,1,file)==1&&fread(&count,4,1,file)==1&&
            indices>=60000&&indices<=300000&&vertices<=65535&&actors==3&&count<=vertices;
        if(valid){
            heads.resize(actors);weights.resize(count);
            valid=fread(heads.data(),sizeof(Point),actors,file)==actors&&
                fread(weights.data(),sizeof(Weight),count,file)==count&&fgetc(file)==EOF;
            for(const auto& p:heads)valid=valid&&std::isfinite(p.x)&&std::isfinite(p.y)&&std::isfinite(p.z);
            for(const auto& w:weights)valid=valid&&w.vertex<vertices&&w.actor<actors&&
                std::isfinite(w.chest)&&std::isfinite(w.head)&&w.chest>=0&&w.chest<=1&&w.head>=0&&w.head<=1;
        }
        fclose(file);if(!valid){indices=0;heads.clear();weights.clear();}return valid;
    }
    class Scope {
        ID3D11DeviceContext* context=nullptr;
        ComPtr<ID3D11Buffer> previous;
        UINT row=0,start=0;
    public:
        void apply(SeatedIdle& idle,ID3D11DeviceContext* ctx,UINT count){
            if(!idle.indices||count!=idle.indices)return;
            ID3D11Buffer* bound=nullptr;ctx->IAGetVertexBuffers(0,1,&bound,&row,&start);
            previous.Attach(bound);
            if(!bound||!idle.buffer(ctx,bound,row,start))return;
            if(!idle.update(ctx))return;
            auto* animatedBuffer=idle.animated.Get();
            ctx->IASetVertexBuffers(0,1,&animatedBuffer,&row,&start);context=ctx;
        }
        ~Scope(){if(context){auto* buffer=previous.Get();context->IASetVertexBuffers(0,1,&buffer,&row,&start);}}
        Scope()=default;
        Scope(const Scope&)=delete;
        Scope& operator=(const Scope&)=delete;
    };
};
}
