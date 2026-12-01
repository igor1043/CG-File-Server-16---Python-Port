#pragma once
#include <d3dcompiler.h>
#include <DirectXMath.h>
#include "../../common/var_room_api.h"

namespace var_feed {
inline thread_local bool lightingDraw=false;
class RoomLight {
    using CameraReader=BOOL(WINAPI*)(var_room::View*);
    CameraReader cameraReader=nullptr;
    ComPtr<ID3D11Buffer> vertex,index,constants;
    UINT stride=0,offset=0,count=0,start=0;
    INT base=0;
    DXGI_FORMAT indexFormat=DXGI_FORMAT_UNKNOWN;
    UINT indexOffset=0;
    uint64_t captured=0;
    bool ownedGeometry=false;
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11VertexShader> vs;
    ComPtr<ID3D11PixelShader> ps;
    ComPtr<ID3D11VertexShader> videoVS;
    ComPtr<ID3D11PixelShader> videoPS;
    struct VideoFrame {ComPtr<ID3D11Texture2D> image;ComPtr<ID3D11RenderTargetView> target;ComPtr<ID3D11ShaderResourceView> view;};
    std::deque<VideoFrame> video;
    ComPtr<ID3D11Texture2D> videoSource;
    ComPtr<ID3D11ShaderResourceView> videoSourceView;
    D3D11_TEXTURE2D_DESC sourceDescription{};
    uint64_t videoStart=0;
    ComPtr<ID3D11InputLayout> input;
    ComPtr<ID3D11Texture2D> shadowTexture,cameraDepth;
    std::array<ComPtr<ID3D11DepthStencilView>,3> shadows;
    ComPtr<ID3D11ShaderResourceView> shadowView;
    ComPtr<ID3D11DepthStencilView> cameraDepthView;
    ComPtr<ID3D11SamplerState> textureSampler,shadowSampler;
    ComPtr<ID3D11DepthStencilState> depthState;
    ComPtr<ID3D11BlendState> blendState;
    ComPtr<ID3D11RasterizerState> rasterState;
    UINT width=0,height=0,samples=0;
    struct alignas(16) Constants {
        DirectX::XMFLOAT4X4 camera,light[3];
        DirectX::XMFLOAT4 sources[3],rects[12],settings;
    };
    static constexpr const char* shader=R"hlsl(
cbuffer Scene:register(b0){row_major float4x4 camera;row_major float4x4 light[3];
 float4 sources[3];float4 rects[12];float4 settings;};
struct Input{float4 p:POSITION;uint n:NORMAL;float2 uv:TEXCOORD;};
struct Pixel{float4 p:SV_POSITION;float3 world:WORLD;float3 normal:NORMAL;float2 uv:TEXCOORD;};
float component(uint p,uint shift){int n=int((p>>shift)&1023);return float(n>=512?n-1024:n)/511;}
Pixel VS(Input i){Pixel o;o.world=i.p.xyz;o.p=mul(float4(i.p.xyz,1),camera);
 o.normal=normalize(float3(component(i.n,0),component(i.n,10),component(i.n,20)));o.uv=i.uv;return o;}
Texture2D<float4> atlas:register(t0);Texture2DArray<float> shadowMaps:register(t1);
Texture2D<float4> sourcePicture:register(t2);
SamplerState textureSampler:register(s0);SamplerComparisonState compareShadow:register(s1);
float visibility(float3 p,int index){float4 q=mul(float4(p,1),light[index]);
 if(q.w<=0)return 1;float3 ndc=q.xyz/q.w;float2 uv=ndc.xy*float2(.5,-.5)+.5;
 if(any(uv<=0)||any(uv>=1)||ndc.z<=0||ndc.z>=1)return 1;
 float value=0;[unroll]for(int y=-1;y<=1;++y)[unroll]for(int x=-1;x<=1;++x)
 value+=shadowMaps.SampleCmpLevelZero(compareShadow,float3(uv+float2(x,y)/1024,index),ndc.z-.00065);
 return value/9;}
Pixel VideoVS(uint id:SV_VertexID){Pixel o=(Pixel)0;float2 uv=float2((id<<1)&2,id&2);
 o.p=float4(uv*float2(2,-2)+float2(-1,1),0,1);o.uv=uv;return o;}
float4 VideoPS(Pixel i):SV_TARGET{return sourcePicture.Sample(textureSampler,i.uv);}
float4 PS(Pixel i):SV_TARGET{float3 colour=atlas.Sample(textureSampler,i.uv).rgb;
 if(settings.z>0)colour=pow(max(0,colour),2.2);
 int monitor=-1;[loop]for(int r=0;r<(int)settings.y;++r)
 if(all(i.uv>=rects[r].xy)&&all(i.uv<=rects[r].zw))monitor=r;
 if(monitor>=0&&settings.w>0){float2 uv=(i.uv-rects[monitor].xy)/(rects[monitor].zw-rects[monitor].xy);
 colour=sourcePicture.Sample(textureSampler,saturate(uv)).rgb;}
 if(monitor<0){float3 normal=normalize(i.normal);float3 energy=.28;
 [unroll]for(int j=0;j<3;++j){float3 delta=sources[j].xyz-i.world;float distance=length(delta);
 float amount=max(0,dot(normal,delta/max(1,distance)))*1.65/(1+distance*distance/220000);
 energy+=float3(.94,.97,1)*amount*visibility(i.world+normal*.35,j);}
 colour*=energy;}
 if(settings.x>0)colour=pow(max(0,colour),1/2.2);
 return float4(saturate(colour),1);}
)hlsl";
    bool initialize(ID3D11Device* dev){
        if(device.Get()==dev&&vs)return true;
        ComPtr<ID3DBlob> vertexCode,pixelCode,videoVertexCode,videoPixelCode,error;
        if(FAILED(D3DCompile(shader,strlen(shader),nullptr,nullptr,nullptr,"VS","vs_5_0",D3DCOMPILE_OPTIMIZATION_LEVEL3,0,&vertexCode,&error))||
           FAILED(D3DCompile(shader,strlen(shader),nullptr,nullptr,nullptr,"PS","ps_5_0",D3DCOMPILE_OPTIMIZATION_LEVEL3,0,&pixelCode,&error))||
           FAILED(D3DCompile(shader,strlen(shader),nullptr,nullptr,nullptr,"VideoVS","vs_5_0",D3DCOMPILE_OPTIMIZATION_LEVEL3,0,&videoVertexCode,&error))||
           FAILED(D3DCompile(shader,strlen(shader),nullptr,nullptr,nullptr,"VideoPS","ps_5_0",D3DCOMPILE_OPTIMIZATION_LEVEL3,0,&videoPixelCode,&error)))return false;
        if(FAILED(dev->CreateVertexShader(vertexCode->GetBufferPointer(),vertexCode->GetBufferSize(),nullptr,&vs))||
           FAILED(dev->CreatePixelShader(pixelCode->GetBufferPointer(),pixelCode->GetBufferSize(),nullptr,&ps))||
           FAILED(dev->CreateVertexShader(videoVertexCode->GetBufferPointer(),videoVertexCode->GetBufferSize(),nullptr,&videoVS))||
           FAILED(dev->CreatePixelShader(videoPixelCode->GetBufferPointer(),videoPixelCode->GetBufferSize(),nullptr,&videoPS)))return false;
        const D3D11_INPUT_ELEMENT_DESC elements[]={
            {"POSITION",0,DXGI_FORMAT_R16G16B16A16_FLOAT,0,0,D3D11_INPUT_PER_VERTEX_DATA,0},
            {"NORMAL",0,DXGI_FORMAT_R32_UINT,0,8,D3D11_INPUT_PER_VERTEX_DATA,0},
            {"TEXCOORD",0,DXGI_FORMAT_R16G16_FLOAT,0,16,D3D11_INPUT_PER_VERTEX_DATA,0}};
        if(FAILED(dev->CreateInputLayout(elements,3,vertexCode->GetBufferPointer(),vertexCode->GetBufferSize(),&input)))return false;
        D3D11_BUFFER_DESC cb{};cb.ByteWidth=sizeof(Constants);cb.Usage=D3D11_USAGE_DEFAULT;cb.BindFlags=D3D11_BIND_CONSTANT_BUFFER;
        if(FAILED(dev->CreateBuffer(&cb,nullptr,&constants)))return false;
        D3D11_TEXTURE2D_DESC texture{};texture.Width=texture.Height=1024;texture.MipLevels=1;texture.ArraySize=3;
        texture.Format=DXGI_FORMAT_R32_TYPELESS;texture.SampleDesc.Count=1;texture.Usage=D3D11_USAGE_DEFAULT;
        texture.BindFlags=D3D11_BIND_DEPTH_STENCIL|D3D11_BIND_SHADER_RESOURCE;
        if(FAILED(dev->CreateTexture2D(&texture,nullptr,&shadowTexture)))return false;
        D3D11_DEPTH_STENCIL_VIEW_DESC dsv{};dsv.Format=DXGI_FORMAT_D32_FLOAT;dsv.ViewDimension=D3D11_DSV_DIMENSION_TEXTURE2DARRAY;
        dsv.Texture2DArray.ArraySize=1;
        for(UINT i=0;i<3;++i){dsv.Texture2DArray.FirstArraySlice=i;if(FAILED(dev->CreateDepthStencilView(shadowTexture.Get(),&dsv,&shadows[i])))return false;}
        D3D11_SHADER_RESOURCE_VIEW_DESC srv{};srv.Format=DXGI_FORMAT_R32_FLOAT;srv.ViewDimension=D3D11_SRV_DIMENSION_TEXTURE2DARRAY;
        srv.Texture2DArray.MipLevels=1;srv.Texture2DArray.ArraySize=3;
        if(FAILED(dev->CreateShaderResourceView(shadowTexture.Get(),&srv,&shadowView)))return false;
        D3D11_SAMPLER_DESC sampler{};sampler.Filter=D3D11_FILTER_MIN_MAG_MIP_LINEAR;
        sampler.AddressU=sampler.AddressV=sampler.AddressW=D3D11_TEXTURE_ADDRESS_CLAMP;sampler.MaxLOD=D3D11_FLOAT32_MAX;
        if(FAILED(dev->CreateSamplerState(&sampler,&textureSampler)))return false;
        sampler.Filter=D3D11_FILTER_COMPARISON_MIN_MAG_LINEAR_MIP_POINT;sampler.ComparisonFunc=D3D11_COMPARISON_LESS_EQUAL;
        if(FAILED(dev->CreateSamplerState(&sampler,&shadowSampler)))return false;
        D3D11_DEPTH_STENCIL_DESC depth{};depth.DepthEnable=TRUE;depth.DepthWriteMask=D3D11_DEPTH_WRITE_MASK_ALL;depth.DepthFunc=D3D11_COMPARISON_LESS_EQUAL;
        if(FAILED(dev->CreateDepthStencilState(&depth,&depthState)))return false;
        D3D11_BLEND_DESC blend{};blend.RenderTarget[0].RenderTargetWriteMask=D3D11_COLOR_WRITE_ENABLE_ALL;
        if(FAILED(dev->CreateBlendState(&blend,&blendState)))return false;
        D3D11_RASTERIZER_DESC raster{};raster.FillMode=D3D11_FILL_SOLID;raster.CullMode=D3D11_CULL_NONE;raster.DepthClipEnable=TRUE;
        if(FAILED(dev->CreateRasterizerState(&raster,&rasterState)))return false;
        device=dev;return true;
    }
    struct State {
        ID3D11DeviceContext* c;
        ComPtr<ID3D11VertexShader> vs;ComPtr<ID3D11PixelShader> ps;ComPtr<ID3D11GeometryShader> gs;
        ComPtr<ID3D11HullShader> hs;ComPtr<ID3D11DomainShader> ds;
        ComPtr<ID3D11InputLayout> input;ComPtr<ID3D11Buffer> vb,ib,vcb,pcb;
        ComPtr<ID3D11DepthStencilState> depth;ComPtr<ID3D11RasterizerState> raster;ComPtr<ID3D11BlendState> blend;
        D3D11_PRIMITIVE_TOPOLOGY topology{};DXGI_FORMAT format{};
        UINT row=0,offset=0,indexOffset=0,reference=0,mask=0,viewCount=16;
        float factor[4]{};D3D11_VIEWPORT views[16]{};
        ID3D11RenderTargetView* targets[8]{};ID3D11DepthStencilView* dsv=nullptr;
        ID3D11ShaderResourceView* resources[3]{};ID3D11SamplerState* samplers[2]{};
        explicit State(ID3D11DeviceContext* context):c(context){
            c->VSGetShader(&vs,nullptr,nullptr);c->PSGetShader(&ps,nullptr,nullptr);c->GSGetShader(&gs,nullptr,nullptr);
            c->HSGetShader(&hs,nullptr,nullptr);c->DSGetShader(&ds,nullptr,nullptr);c->IAGetInputLayout(&input);
            c->IAGetVertexBuffers(0,1,&vb,&row,&offset);c->IAGetIndexBuffer(&ib,&format,&indexOffset);c->IAGetPrimitiveTopology(&topology);
            c->VSGetConstantBuffers(0,1,&vcb);c->PSGetConstantBuffers(0,1,&pcb);c->PSGetShaderResources(0,3,resources);c->PSGetSamplers(0,2,samplers);
            c->OMGetRenderTargets(8,targets,&dsv);c->OMGetDepthStencilState(&depth,&reference);c->OMGetBlendState(&blend,factor,&mask);
            c->RSGetState(&raster);c->RSGetViewports(&viewCount,views);
        }
        ~State(){
            c->VSSetShader(vs.Get(),nullptr,0);c->PSSetShader(ps.Get(),nullptr,0);c->GSSetShader(gs.Get(),nullptr,0);
            c->HSSetShader(hs.Get(),nullptr,0);c->DSSetShader(ds.Get(),nullptr,0);c->IASetInputLayout(input.Get());
            auto* v=vb.Get();c->IASetVertexBuffers(0,1,&v,&row,&offset);c->IASetIndexBuffer(ib.Get(),format,indexOffset);c->IASetPrimitiveTopology(topology);
            auto* vbuffer=vcb.Get();auto* pbuffer=pcb.Get();c->VSSetConstantBuffers(0,1,&vbuffer);c->PSSetConstantBuffers(0,1,&pbuffer);
            ID3D11ShaderResourceView* empty[3]{};c->PSSetShaderResources(0,3,empty);c->OMSetRenderTargets(8,targets,dsv);
            c->PSSetShaderResources(0,3,resources);c->PSSetSamplers(0,2,samplers);c->OMSetDepthStencilState(depth.Get(),reference);
            c->OMSetBlendState(blend.Get(),factor,mask);c->RSSetState(raster.Get());c->RSSetViewports(viewCount,views);
            for(auto* p:targets)if(p)p->Release();if(dsv)dsv->Release();
            for(auto* p:resources)if(p)p->Release();for(auto* p:samplers)if(p)p->Release();
        }
    };
public:
    static constexpr unsigned videoIntervalMs=50,minimumVideoFrames=8;
    void clearVideo(){video.clear();videoSourceView.Reset();videoSource.Reset();videoStart=0;}
    size_t videoFrames()const{return video.size();}
    void beginVideo(uint64_t now){videoStart=now;}
    bool captureVideo(ID3D11DeviceContext* ctx,IDXGISwapChain* chain){
        ComPtr<ID3D11Device> dev;ctx->GetDevice(&dev);if(!initialize(dev.Get()))return false;
        ComPtr<ID3D11Texture2D> back;if(FAILED(chain->GetBuffer(0,IID_PPV_ARGS(&back))))return false;
        D3D11_TEXTURE2D_DESC desc{};back->GetDesc(&desc);
        const bool bgra=desc.Format==DXGI_FORMAT_B8G8R8A8_UNORM||desc.Format==DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
        const bool rgba=desc.Format==DXGI_FORMAT_R8G8B8A8_UNORM||desc.Format==DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;
        if((!bgra&&!rgba)||desc.SampleDesc.Count!=1||desc.Width<640||desc.Height<360)return false;
        const UINT cropW=(std::min)(desc.Width,desc.Height*16/9),cropH=(std::min)(desc.Height,cropW*9/16);
        if(!videoSource||sourceDescription.Width!=desc.Width||sourceDescription.Height!=desc.Height||sourceDescription.Format!=desc.Format){
            clearVideo();sourceDescription=desc;
            auto copy=desc;copy.Width=cropW;copy.Height=cropH;copy.MipLevels=copy.ArraySize=1;
            copy.Usage=D3D11_USAGE_DEFAULT;copy.BindFlags=D3D11_BIND_SHADER_RESOURCE;copy.CPUAccessFlags=copy.MiscFlags=0;
            copy.Format=bgra?DXGI_FORMAT_B8G8R8A8_TYPELESS:DXGI_FORMAT_R8G8B8A8_TYPELESS;
            if(FAILED(dev->CreateTexture2D(&copy,nullptr,&videoSource)))return false;
            D3D11_SHADER_RESOURCE_VIEW_DESC srv{};srv.Format=bgra?DXGI_FORMAT_B8G8R8A8_UNORM:DXGI_FORMAT_R8G8B8A8_UNORM;
            srv.ViewDimension=D3D11_SRV_DIMENSION_TEXTURE2D;srv.Texture2D.MipLevels=1;
            if(FAILED(dev->CreateShaderResourceView(videoSource.Get(),&srv,&videoSourceView)))return false;
        }
        const UINT left=(desc.Width-cropW)/2,top=(desc.Height-cropH)/2;
        const D3D11_BOX crop{left,top,0,left+cropW,top+cropH,1};
        ctx->CopySubresourceRegion(videoSource.Get(),0,0,0,0,back.Get(),0,&crop);
        VideoFrame frame;
        if(video.size()>=24){frame=std::move(video.front());video.pop_front();}
        else{
            D3D11_TEXTURE2D_DESC image{};image.Width=1280;image.Height=720;image.MipLevels=0;image.ArraySize=1;
            image.Format=DXGI_FORMAT_R8G8B8A8_TYPELESS;image.SampleDesc.Count=1;image.BindFlags=D3D11_BIND_RENDER_TARGET|D3D11_BIND_SHADER_RESOURCE;
            image.MiscFlags=D3D11_RESOURCE_MISC_GENERATE_MIPS;
            if(FAILED(dev->CreateTexture2D(&image,nullptr,&frame.image)))return false;
            D3D11_RENDER_TARGET_VIEW_DESC rtv{};rtv.Format=DXGI_FORMAT_R8G8B8A8_UNORM;rtv.ViewDimension=D3D11_RTV_DIMENSION_TEXTURE2D;
            D3D11_SHADER_RESOURCE_VIEW_DESC srv{};srv.Format=DXGI_FORMAT_R8G8B8A8_UNORM_SRGB;srv.ViewDimension=D3D11_SRV_DIMENSION_TEXTURE2D;srv.Texture2D.MipLevels=UINT32_MAX;
            if(FAILED(dev->CreateRenderTargetView(frame.image.Get(),&rtv,&frame.target))||
               FAILED(dev->CreateShaderResourceView(frame.image.Get(),&srv,&frame.view)))return false;
        }
        {
            State saved(ctx);lightingDraw=true;
            auto* target=frame.target.Get();ctx->OMSetRenderTargets(1,&target,nullptr);ctx->OMSetDepthStencilState(nullptr,0);
            ctx->OMSetBlendState(blendState.Get(),nullptr,UINT32_MAX);ctx->RSSetState(rasterState.Get());
            D3D11_VIEWPORT viewport{0,0,1280,720,0,1};ctx->RSSetViewports(1,&viewport);
            ctx->IASetInputLayout(nullptr);ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ctx->VSSetShader(videoVS.Get(),nullptr,0);ctx->PSSetShader(videoPS.Get(),nullptr,0);
            ctx->GSSetShader(nullptr,nullptr,0);ctx->HSSetShader(nullptr,nullptr,0);ctx->DSSetShader(nullptr,nullptr,0);
            auto* source=videoSourceView.Get();ctx->PSSetShaderResources(2,1,&source);auto* sampler=textureSampler.Get();ctx->PSSetSamplers(0,1,&sampler);
            ctx->Draw(3,0);ctx->OMSetRenderTargets(0,nullptr,nullptr);ctx->GenerateMips(frame.view.Get());lightingDraw=false;
        }
        video.push_back(std::move(frame));return true;
    }
    bool prepare(ID3D11DeviceContext* ctx){
        ComPtr<ID3D11Device> dev;ctx->GetDevice(&dev);return initialize(dev.Get());
    }
    bool prepareSurface(ID3D11DeviceContext* ctx,IDXGISwapChain* chain){
        ComPtr<ID3D11Texture2D> back;if(FAILED(chain->GetBuffer(0,IID_PPV_ARGS(&back))))return false;
        D3D11_TEXTURE2D_DESC desc{};back->GetDesc(&desc);
        if(width!=desc.Width||height!=desc.Height||samples!=desc.SampleDesc.Count||!cameraDepthView){
            ComPtr<ID3D11Device> dev;ctx->GetDevice(&dev);
            cameraDepthView.Reset();cameraDepth.Reset();auto depth=desc;depth.Format=DXGI_FORMAT_D32_FLOAT;depth.BindFlags=D3D11_BIND_DEPTH_STENCIL;
            depth.Usage=D3D11_USAGE_DEFAULT;depth.CPUAccessFlags=depth.MiscFlags=0;
            if(FAILED(dev->CreateTexture2D(&depth,nullptr,&cameraDepth))||FAILED(dev->CreateDepthStencilView(cameraDepth.Get(),nullptr,&cameraDepthView)))return false;
            width=desc.Width;height=desc.Height;samples=desc.SampleDesc.Count;
        }
        ComPtr<ID3D11RenderTargetView> target;return SUCCEEDED(device->CreateRenderTargetView(back.Get(),nullptr,&target));
    }
    void capture(ID3D11DeviceContext* ctx,UINT indices,UINT first,INT baseVertex){
        ctx->IAGetVertexBuffers(0,1,vertex.ReleaseAndGetAddressOf(),&stride,&offset);
        ctx->IAGetIndexBuffer(index.ReleaseAndGetAddressOf(),&indexFormat,&indexOffset);
        count=indices;start=first;base=baseVertex;captured=GetTickCount64();
        ownedGeometry=false;
    }
    void geometry(ID3D11Buffer* vertices,ID3D11Buffer* indices,UINT indicesCount){
        vertex=vertices;index=indices;stride=20;offset=start=indexOffset=0;base=0;
        count=indicesCount;indexFormat=DXGI_FORMAT_R16_UINT;ownedGeometry=true;
    }
    template<class Rect>
    bool present(ID3D11DeviceContext* ctx,IDXGISwapChain* chain,uint64_t now,ID3D11ShaderResourceView* atlas,const Rect* rects,unsigned rectangles,SeatedIdle* idle=nullptr){
        using namespace DirectX;
        if(!vertex||!index||stride!=20||(!ownedGeometry&&(now<captured||now-captured>200))||rectangles>12)return false;
        if(!cameraReader){auto module=GetModuleHandleW(L"extra_scenes.dll");if(module)cameraReader=reinterpret_cast<CameraReader>(GetProcAddress(module,"Fifa16ReadVarCamera"));}
        var_room::View camera;if(!cameraReader||!cameraReader(&camera))return false;
        // The producer can publish a newer camera while Present is running,
        // especially on the first room frame. Compare against the time after
        // the snapshot read, rather than rejecting that valid update.
        now=GetTickCount64();
        if(camera.size!=sizeof(camera)||camera.version!=1||now<camera.tick||now-camera.tick>200)return false;
        ComPtr<ID3D11Device> dev;ctx->GetDevice(&dev);if(!initialize(dev.Get()))return false;
        ComPtr<ID3D11Texture2D> back;if(FAILED(chain->GetBuffer(0,IID_PPV_ARGS(&back))))return false;
        D3D11_TEXTURE2D_DESC desc{};back->GetDesc(&desc);
        if(!prepareSurface(ctx,chain))return false;
        ComPtr<ID3D11RenderTargetView> target;if(FAILED(dev->CreateRenderTargetView(back.Get(),nullptr,&target)))return false;
        Constants data{};XMFLOAT4X4 transform;memcpy(&transform,camera.matrix,sizeof(transform));transform._42-=var_room::anchorHeight;
        const auto view=XMMatrixInverse(nullptr,XMLoadFloat4x4(&transform));
        XMStoreFloat4x4(&data.camera,view*XMMatrixPerspectiveFovRH(camera.fov,float(width)/float(height),1,3000));
        for(unsigned i=0;i<3;++i){
            const float x=(float(i)-1)*260;data.sources[i]={x,192,195,1};
            const auto lightView=XMMatrixLookAtRH(XMVectorSet(x,192,195,1),XMVectorSet(x,-130,195,1),XMVectorSet(0,0,-1,0));
            XMStoreFloat4x4(&data.light[i],lightView*XMMatrixPerspectiveFovRH(2.3f,1,2,800));
        }
        for(unsigned i=0;i<rectangles;++i)data.rects[i]={rects[i].x/4096.f,rects[i].y/4096.f,(rects[i].x+rects[i].w)/4096.f,(rects[i].y+rects[i].h)/4096.f};
        const bool srgb=desc.Format==DXGI_FORMAT_R8G8B8A8_UNORM_SRGB||desc.Format==DXGI_FORMAT_B8G8R8A8_UNORM_SRGB;
        D3D11_SHADER_RESOURCE_VIEW_DESC atlasFormat{};atlas->GetDesc(&atlasFormat);
        const bool linearAtlas=atlasFormat.Format==DXGI_FORMAT_BC3_UNORM_SRGB;
        data.settings={srgb?0.f:1.f,float(rectangles),linearAtlas?0.f:1.f,video.size()>=minimumVideoFrames?1.f:0.f};
        State saved(ctx);lightingDraw=true;
        auto* vertices=vertex.Get();ctx->IASetVertexBuffers(0,1,&vertices,&stride,&offset);ctx->IASetIndexBuffer(index.Get(),indexFormat,indexOffset);
        SeatedIdle::Scope seated;if(idle)seated.apply(*idle,ctx,count);
        ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);ctx->IASetInputLayout(input.Get());ctx->VSSetShader(vs.Get(),nullptr,0);
        ctx->GSSetShader(nullptr,nullptr,0);ctx->HSSetShader(nullptr,nullptr,0);ctx->DSSetShader(nullptr,nullptr,0);ctx->RSSetState(rasterState.Get());
        ctx->OMSetDepthStencilState(depthState.Get(),0);ctx->OMSetBlendState(blendState.Get(),nullptr,UINT32_MAX);
        auto* buffer=constants.Get();ctx->VSSetConstantBuffers(0,1,&buffer);ctx->PSSetConstantBuffers(0,1,&buffer);
        ID3D11ShaderResourceView* empty[3]{};ctx->PSSetShaderResources(0,3,empty);ctx->PSSetShader(nullptr,nullptr,0);
        const auto cameraMatrix=data.camera;D3D11_VIEWPORT viewport{0,0,1024,1024,0,1};ctx->RSSetViewports(1,&viewport);
        for(unsigned i=0;i<3;++i){
            data.camera=data.light[i];ctx->UpdateSubresource(constants.Get(),0,nullptr,&data,0,0);
            ctx->OMSetRenderTargets(0,nullptr,shadows[i].Get());ctx->ClearDepthStencilView(shadows[i].Get(),D3D11_CLEAR_DEPTH,1,0);
            ctx->DrawIndexed(count,start,base);
        }
        data.camera=cameraMatrix;ctx->UpdateSubresource(constants.Get(),0,nullptr,&data,0,0);
        auto* colour=target.Get();ctx->OMSetRenderTargets(1,&colour,cameraDepthView.Get());ctx->ClearDepthStencilView(cameraDepthView.Get(),D3D11_CLEAR_DEPTH,1,0);
        const float roomBackdrop[]={.012f,.018f,.032f,1};ctx->ClearRenderTargetView(colour,roomBackdrop);
        viewport.Width=float(width);viewport.Height=float(height);ctx->RSSetViewports(1,&viewport);ctx->PSSetShader(ps.Get(),nullptr,0);
        ID3D11ShaderResourceView* picture=nullptr;
        if(video.size()>=minimumVideoFrames)picture=video[size_t((now>=videoStart?now-videoStart:0)/videoIntervalMs)%video.size()].view.Get();
        ID3D11ShaderResourceView* textures[]={atlas,shadowView.Get(),picture};ctx->PSSetShaderResources(0,3,textures);
        ID3D11SamplerState* samplers[]={textureSampler.Get(),shadowSampler.Get()};ctx->PSSetSamplers(0,2,samplers);ctx->DrawIndexed(count,start,base);
        lightingDraw=false;return true;
    }
};
}
