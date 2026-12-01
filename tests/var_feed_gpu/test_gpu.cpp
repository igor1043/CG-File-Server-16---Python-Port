#define NOMINMAX
#include <windows.h>
#include <cassert>
#include <fstream>
#include "../../server16_py/d3d_overlay/var_room_feed.h"
#include "../../native_mods/extra_scenes/var_opening.h"

using namespace var_feed;
static void logline(const char* line){puts(line);}

int wmain(int argc,wchar_t** argv){
    setvbuf(stdout,nullptr,_IONBF,0);assert(argc==2);
    auto camera=LoadLibraryW(L".\\extra_scenes.dll"),room=LoadLibraryW(L".\\var_cabin.dll");
    assert(camera&&room);
    auto request=reinterpret_cast<void(WINAPI*)(unsigned,uint64_t,unsigned)>(GetProcAddress(camera,"SetRequest"));
    auto eligibility=reinterpret_cast<void(WINAPI*)(unsigned)>(GetProcAddress(room,"SetEligibility"));
    assert(request&&eligibility);
    WNDCLASSW wc{};wc.lpfnWndProc=DefWindowProcW;wc.hInstance=GetModuleHandleW(nullptr);wc.lpszClassName=L"VAROpeningVideoVerification";
    assert(RegisterClassW(&wc));
    HWND window=CreateWindowW(wc.lpszClassName,L"VAR video test",WS_OVERLAPPEDWINDOW,0,0,1280,720,nullptr,nullptr,wc.hInstance,nullptr);
    assert(window); // Intentionally hidden. No game or user window is changed.
    DXGI_SWAP_CHAIN_DESC sd{};sd.BufferCount=1;sd.BufferDesc.Width=1280;sd.BufferDesc.Height=720;
    sd.BufferDesc.Format=DXGI_FORMAT_R8G8B8A8_UNORM;sd.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT;
    sd.OutputWindow=window;sd.Windowed=TRUE;sd.SampleDesc.Count=1;
    ComPtr<IDXGISwapChain> chain;ComPtr<ID3D11Device> dev;ComPtr<ID3D11DeviceContext> ctx;
    assert(SUCCEEDED(D3D11CreateDeviceAndSwapChain(nullptr,D3D_DRIVER_TYPE_WARP,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&sd,&chain,&dev,nullptr,&ctx)));
    ComPtr<ID3D11Texture2D> back;assert(SUCCEEDED(chain->GetBuffer(0,IID_PPV_ARGS(&back))));
    ComPtr<ID3D11RenderTargetView> rtv;assert(SUCCEEDED(dev->CreateRenderTargetView(back.Get(),nullptr,&rtv)));
    D3D11_TEXTURE2D_DESC depthDesc{};depthDesc.Width=1280;depthDesc.Height=720;depthDesc.ArraySize=depthDesc.MipLevels=depthDesc.SampleDesc.Count=1;
    depthDesc.Format=DXGI_FORMAT_D32_FLOAT;depthDesc.BindFlags=D3D11_BIND_DEPTH_STENCIL;
    ComPtr<ID3D11Texture2D> nativeDepth;ComPtr<ID3D11DepthStencilView> nativeDSV;
    assert(SUCCEEDED(dev->CreateTexture2D(&depthDesc,nullptr,&nativeDepth)));
    assert(SUCCEEDED(dev->CreateDepthStencilView(nativeDepth.Get(),nullptr,&nativeDSV)));
    ctx->OMSetRenderTargets(1,rtv.GetAddressOf(),nativeDSV.Get());
    ComPtr<ID3D11DeviceContext1> context1;assert(SUCCEEDED(ctx.As(&context1)));
    D3D11_BUFFER_DESC constantsDesc{};constantsDesc.ByteWidth=4096;constantsDesc.BindFlags=D3D11_BIND_CONSTANT_BUFFER;
    ComPtr<ID3D11Buffer> nativeConstants;assert(SUCCEEDED(dev->CreateBuffer(&constantsDesc,nullptr,&nativeConstants)));
    UINT firstConstant=16,constantCount=32;
    context1->PSSetConstantBuffers1(0,1,nativeConstants.GetAddressOf(),&firstConstant,&constantCount);
    D3D11_TEXTURE2D_DESC td{};back->GetDesc(&td);td.Usage=D3D11_USAGE_STAGING;td.BindFlags=0;td.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
    ComPtr<ID3D11Texture2D> staging;assert(SUCCEEDED(dev->CreateTexture2D(&td,nullptr,&staging)));
    const float green[]={.08f,.65f,.10f,1},red[]={.75f,.08f,.06f,1},blue[]={.04f,.07f,.85f,1};
    Replay feed;feed.init(argv[1],logline);
    auto present=[&](){
        feed.present(ctx.Get(),chain.Get(),GetTickCount64());
        ComPtr<ID3D11RenderTargetView> restored;ComPtr<ID3D11DepthStencilView> depth;
        ctx->OMGetRenderTargets(1,&restored,&depth);
        assert(restored.Get()==rtv.Get()&&depth.Get()==nativeDSV.Get());
        ComPtr<ID3D11Buffer> constants;UINT first=0,count=0;
        context1->PSGetConstantBuffers1(0,1,&constants,&first,&count);
        assert(constants.Get()==nativeConstants.Get()&&first==firstConstant&&count==constantCount);
        assert(!lightingDraw);
    };
    auto pixels=[&](){
        ctx->CopyResource(staging.Get(),back.Get());D3D11_MAPPED_SUBRESOURCE map{};
        assert(SUCCEEDED(ctx->Map(staging.Get(),0,D3D11_MAP_READ,0,&map)));
        std::vector<uint8_t> result(1280*720*4);
        for(unsigned y=0;y<720;++y)memcpy(result.data()+size_t(y)*1280*4,static_cast<const uint8_t*>(map.pData)+size_t(y)*map.RowPitch,1280*4);
        ctx->Unmap(staging.Get(),0);return result;
    };
    auto monitorColour=[&](const std::vector<uint8_t>& image,unsigned x,unsigned y){
        const auto* p=image.data()+(size_t(y)*1280+x)*4;
        assert(p[2]<p[0]+p[1]); // Never the blue, post-cut image.
        assert(p[0]>p[1]*2||p[1]>p[0]*2);
        return p[0]>p[1]?1u:2u;
    };
    eligibility(var_room::Eligible|var_room::Bound);request(0,0,0);present();assert(!feed.presentationReady(1));
    puts("PASS disabled/idle VAR: no cut or video prepared");
    eligibility(0);ctx->ClearRenderTargetView(rtv.Get(),green);request(1,1,var_room::Video);present();assert(!feed.presentationReady(1));
    eligibility(var_room::Eligible|var_room::Bound);present();assert(!feed.presentationReady(1));
    for(unsigned i=1;i<RoomLight::minimumVideoFrames;++i){Sleep(75);present();}
    assert(feed.presentationReady(1)&&!feed.presentationReady(99));
    request(2,1,var_room::Video);present();assert(feed.presentationReady(1));
    puts("PASS cold scene: producer update during Present remains valid and the initial room video renders");

    extra::OpeningRoomCut opening;const extra::OpeningSample sample{1,12,true,false};
    bool offered=false;unsigned captures=0;
    const auto start=GetTickCount64();
    request(1,2,var_room::Video);
    while(!offered&&GetTickCount64()-start<6000){
        ctx->ClearRenderTargetView(rtv.Get(),captures%2?red:green);present();
        offered=opening.offer(sample,feed.presentationReady(2),GetTickCount64(),2500,7200,true);
        ++captures;if(!offered)Sleep(75);
    }
    assert(offered&&captures>24);opening.applied(GetTickCount64());
    request(2,2,var_room::Video);
    std::array<unsigned,6> colours{};
    auto advanced=[&](){return std::all_of(colours.begin(),colours.end(),[](unsigned value){return value==3;});};
    for(unsigned i=0;i<16&&!advanced();++i){
        ctx->ClearRenderTargetView(rtv.Get(),blue);present();assert(feed.presentationReady(2));
        const auto image=pixels();
        unsigned monitor=0;
        for(const auto point:{std::pair<unsigned,unsigned>{350,290},{640,290},{935,290},{355,418},{600,418},{920,418}})
            colours[monitor++]|=monitorColour(image,point.first,point.second);
        if(!i){std::ofstream out("opening.rgba",std::ios::binary);out.write(reinterpret_cast<const char*>(image.data()),image.size());}
        Sleep(35);
    }
    assert(advanced());
    puts("PASS opening: 2.5-second preparation, rolling previous frames and moving video on all six monitors, with no post-cut feedback capture");

    request(0,0,0);present();assert(!feed.presentationReady(2));Sleep(1550);present();
    request(1,3,var_room::Video);ctx->ClearRenderTargetView(rtv.Get(),green);present();
    assert(!feed.presentationReady(3));
    for(unsigned i=1;i<RoomLight::minimumVideoFrames;++i){Sleep(75);present();}
    assert(feed.presentationReady(3));request(2,3,var_room::Video);present();assert(feed.presentationReady(3));
    puts("PASS subsequent incident: a separate fresh video buffer is prepared and played after the opening cache is released");
    eligibility(0);present();assert(!feed.presentationReady(3));
    eligibility(var_room::Eligible|var_room::Bound);request(1,4,0);present();assert(feed.presentationReady(4));
    request(0,0,0);present();assert(!feed.presentationReady(4));
    puts("PASS competition gating, request isolation and video-disabled fallback");
    ComPtr<ID3D11DeviceContext> deferred;assert(SUCCEEDED(dev->CreateDeferredContext(0,&deferred)));
    RoomLight unsupported;assert(!unsupported.captureVideo(deferred.Get(),chain.Get()));
    assert(!lightingDraw);
    ctx->ClearState();rtv.Reset();back.Reset();
    assert(SUCCEEDED(chain->ResizeBuffers(1,1280,720,DXGI_FORMAT_R8G8B8A8_UNORM,0)));
    puts("PASS native colour/depth/packed constants restored after every capture and room frame; unsupported context skipped and no swap-chain reference retained");
    DestroyWindow(window);
}
