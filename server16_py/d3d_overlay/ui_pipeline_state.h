#pragma once
#include <d3d11_1.h>
#include <d3d11_3.h>
#include <wrl/client.h>

namespace clubgfx {
struct NativeContext {
 Microsoft::WRL::ComPtr<ID3D11DeviceContext4> owner;
 ID3D11DeviceContext* value;
 explicit NativeContext(ID3D11DeviceContext* candidate):value(candidate){
  if(candidate&&SUCCEEDED(candidate->QueryInterface(__uuidof(ID3D11DeviceContext4),reinterpret_cast<void**>(owner.GetAddressOf()))))value=owner.Get();
 }
};


// Use the context's factory as the cache identity as well as the drawing
// factory. A swapchain proxy and its native device represent the same GPU.
struct NativeDevice {
 Microsoft::WRL::ComPtr<ID3D11Device> value;
 explicit NativeDevice(ID3D11Device* candidate){
  if(!candidate)return;
  Microsoft::WRL::ComPtr<ID3D11DeviceContext> context;candidate->GetImmediateContext(&context);
  if(context){NativeContext native(context.Get());native.value->GetDevice(&value);}
  if(!value)value=candidate;
 }
};

// Both pointers own a reference (as returned by GetDevice/GetImmediateContext).
// Resolve the context AND resource factory together. A native state swap with
// draws through an old ReShade wrapper corrupts its cached depth-view binding.
inline void useNativeDeviceContext(ID3D11Device*& device,ID3D11DeviceContext*& context){
 if(!context)return;
 NativeContext native(context);
 ID3D11Device* owner=nullptr;native.value->GetDevice(&owner);if(!owner)return;
 native.value->AddRef();context->Release();if(device)device->Release();
 context=native.value;device=owner;
}

// The UI owns a complete D3D11 state object. Restoring the game's state does
// not replay individual IA bindings through animation/material interception.
struct UiPipelineState {
 ID3D11Device* device=nullptr;
 ID3D11DeviceContext1* context=nullptr;
 ID3DDeviceContextState* ui=nullptr,*previous=nullptr;
 unsigned enters=0,restores=0,unsupported=0;
 HRESULT error=S_OK;
 bool active=false;
 void leave(){
  if(!active)return;
  // Drop UI bindings while its own state is active; never retain a swap-chain
  // RTV/SRV across ResizeBuffers in windowed mode.
  context->ClearState();
  context->SwapDeviceContextState(previous,nullptr);
  previous->Release();previous=nullptr;active=false;++restores;
 }
 void clear(){
  leave();if(ui)ui->Release();if(context)context->Release();if(device)device->Release();
  ui=nullptr;context=nullptr;device=nullptr;
 }
 bool enter(ID3D11DeviceContext* candidate){
  if(active||!candidate||candidate->GetType()!=D3D11_DEVICE_CONTEXT_IMMEDIATE)return false;
  // ReShade 0.16 wraps Context1 and caches OM state, but forwards newer
  // interface queries to the actual runtime. Its native COM interface lets
  // an isolated UI pass avoid changing that wrapper's game-state cache.
  NativeContext native(candidate);candidate=native.value;
  ID3D11Device* owner=nullptr;candidate->GetDevice(&owner);if(!owner)return false;
  if(owner!=device){clear();device=owner;owner=nullptr;}
  if(owner)owner->Release();
  if(!context){error=candidate->QueryInterface(__uuidof(ID3D11DeviceContext1),(void**)&context);if(FAILED(error)){++unsupported;return false;}}
  if(!ui){
   ID3D11Device1* version=nullptr;error=device->QueryInterface(__uuidof(ID3D11Device1),(void**)&version);
   if(FAILED(error)){++unsupported;return false;}
   D3D_FEATURE_LEVEL feature=device->GetFeatureLevel(),selected{};
   UINT flags=(device->GetCreationFlags()&D3D11_CREATE_DEVICE_SINGLETHREADED)?D3D11_1_CREATE_DEVICE_CONTEXT_STATE_SINGLETHREADED:0;
   error=version->CreateDeviceContextState(flags,&feature,1,D3D11_SDK_VERSION,__uuidof(ID3D11Device1),&selected,&ui);
   version->Release();if(FAILED(error)){++unsupported;return false;}
  }
  context->SwapDeviceContextState(ui,&previous);
  if(!previous){++unsupported;return false;}
  active=true;++enters;return true;
 }
};
}
