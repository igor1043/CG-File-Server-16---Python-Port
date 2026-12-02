#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <d3d11_3.h>
#include <wrl/client.h>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
#include "../../server16_py/d3d_overlay/ui_pipeline_state.h"
using Microsoft::WRL::ComPtr;
static HWND window(){WNDCLASSW wc{};wc.lpfnWndProc=DefWindowProcW;wc.hInstance=GetModuleHandleW(nullptr);wc.lpszClassName=L"RVCompatProbe";RegisterClassW(&wc);return CreateWindowW(wc.lpszClassName,L"DirectX compatibility test",WS_POPUP,0,0,640,360,nullptr,nullptr,wc.hInstance,nullptr);}
static int create(unsigned index,bool software){
 HWND w=window();DXGI_SWAP_CHAIN_DESC sd{};sd.BufferCount=1;sd.BufferDesc.Width=640;sd.BufferDesc.Height=360;sd.BufferDesc.Format=DXGI_FORMAT_R8G8B8A8_UNORM;sd.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT;sd.OutputWindow=w;sd.SampleDesc.Count=1;sd.Windowed=TRUE;
 ComPtr<IDXGISwapChain>s;ComPtr<ID3D11Device>d;ComPtr<ID3D11DeviceContext>c;
 HRESULT hr=D3D11CreateDeviceAndSwapChain(nullptr,software?D3D_DRIVER_TYPE_WARP:D3D_DRIVER_TYPE_HARDWARE,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&sd,&s,&d,nullptr,&c);
 if(FAILED(hr)){printf("CREATE_FAIL %u %08x\n",index,(unsigned)hr);DestroyWindow(w);return 1;}
 auto table=*reinterpret_cast<void***>(s.Get());MEMORY_BASIC_INFORMATION before{};VirtualQuery(table,&before,sizeof before);
 printf("PROBE %u swap=%p table=%p type=%lx present=%p\n",index,s.Get(),table,before.Type,table[8]);fflush(stdout);
 s.Reset();d.Reset();c.Reset();MEMORY_BASIC_INFORMATION after{};VirtualQuery(table,&after,sizeof after);
 printf("RELEASE %u table_state=%lx type=%lx\n",index,after.State,after.Type);fflush(stdout);DestroyWindow(w);return 0;
}
static int state(bool nativeDraw,bool software,bool helper=false){
 ComPtr<ID3D11Device>d;ComPtr<ID3D11DeviceContext>c;
 HRESULT hr=D3D11CreateDevice(nullptr,software?D3D_DRIVER_TYPE_WARP:D3D_DRIVER_TYPE_HARDWARE,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&d,nullptr,&c);
 if(FAILED(hr))return 2;clubgfx::NativeContext native(c.Get());ComPtr<ID3D11Device>nd;native.value->GetDevice(&nd);
 printf("CONTEXT wrapped=%p native=%p device=%p native_device=%p\n",c.Get(),native.value,d.Get(),nd.Get());fflush(stdout);
 auto make=[&](ID3D11Device*dev,ComPtr<ID3D11RenderTargetView>&color,ComPtr<ID3D11DepthStencilView>&depth){
  D3D11_TEXTURE2D_DESC td{};td.Width=td.Height=16;td.MipLevels=td.ArraySize=td.SampleDesc.Count=1;td.Format=DXGI_FORMAT_R8G8B8A8_UNORM;td.BindFlags=D3D11_BIND_RENDER_TARGET;ComPtr<ID3D11Texture2D>texture;
  if(FAILED(dev->CreateTexture2D(&td,nullptr,&texture))||FAILED(dev->CreateRenderTargetView(texture.Get(),nullptr,&color)))return false;
  texture.Reset();td.Format=DXGI_FORMAT_D24_UNORM_S8_UINT;td.BindFlags=D3D11_BIND_DEPTH_STENCIL;
  return SUCCEEDED(dev->CreateTexture2D(&td,nullptr,&texture))&&SUCCEEDED(dev->CreateDepthStencilView(texture.Get(),nullptr,&depth));
 };
 ComPtr<ID3D11RenderTargetView>game,ui;ComPtr<ID3D11DepthStencilView>gameDepth,uiDepth;
 ComPtr<ID3D11Device>drawDevice=d;ComPtr<ID3D11DeviceContext>drawContext=c;
 if(helper){auto* device=drawDevice.Detach();auto* context=drawContext.Detach();clubgfx::useNativeDeviceContext(device,context);drawDevice.Attach(device);drawContext.Attach(context);}
 if(!make(d.Get(),game,gameDepth)||!make(nativeDraw?nd.Get():drawDevice.Get(),ui,uiDepth))return 3;
 ID3D11RenderTargetView*rt=game.Get();c->OMSetRenderTargets(1,&rt,gameDepth.Get());
 ComPtr<ID3D11RenderTargetView>beforeColor;ComPtr<ID3D11DepthStencilView>beforeDepth;
 c->OMGetRenderTargets(1,&beforeColor,&beforeDepth);
 printf("BASELINE returned_depth=%p expected=%p returned_color=%p expected=%p\n",beforeDepth.Get(),gameDepth.Get(),beforeColor.Get(),game.Get());
 clubgfx::UiPipelineState pipeline;
 for(unsigned frame=0;frame<16;++frame){
  if(!pipeline.enter(helper?drawContext.Get():c.Get()))return 4;
  auto ctx=nativeDraw?static_cast<ID3D11DeviceContext*>(pipeline.context):drawContext.Get();rt=ui.Get();ctx->OMSetRenderTargets(1,&rt,uiDepth.Get());
  float color[]={1.f,0.f,1.f,1.f};ctx->ClearRenderTargetView(rt,color);pipeline.leave();
  ComPtr<ID3D11RenderTargetView>observed;ComPtr<ID3D11DepthStencilView>depth;
  c->OMGetRenderTargets(1,&observed,&depth);
  printf("FRAME %u returned_depth=%p expected=%p returned_color=%p expected=%p\n",frame,depth.Get(),gameDepth.Get(),observed.Get(),game.Get());fflush(stdout);
  if(observed.Get()!=beforeColor.Get()||depth.Get()!=beforeDepth.Get()){puts("BROKEN_WRAPPER_CACHE");return 10;}
 }
 pipeline.clear();c->ClearState();puts("PASS isolated state and game depth restored");return 0;
}
int main(int argc,char**argv){SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);setvbuf(stdout,nullptr,_IONBF,0);bool warp=argc>2&&strcmp(argv[2],"warp")==0;
 const char*mode=argc>1?argv[1]:"serial";
 if(!strcmp(mode,"wrapped"))return state(false,warp);
 if(!strcmp(mode,"native"))return state(true,warp);
 if(!strcmp(mode,"helper"))return state(false,warp,true);
 if(!strcmp(mode,"parallel")){std::vector<std::thread>threads;for(unsigned i=0;i<8;++i)threads.emplace_back([i,warp](){create(i,warp);});for(auto&t:threads)t.join();return 0;}
 for(unsigned i=0;i<8;++i)if(create(i,warp))return 1;return 0;
}
