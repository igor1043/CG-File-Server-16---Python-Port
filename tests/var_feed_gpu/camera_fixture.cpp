#define NOMINMAX
#include <windows.h>
#include "../../native_mods/extra_scenes/var_opening.h"

static var_room::Request request;
extern "C" __declspec(dllexport) void WINAPI SetRequest(unsigned phase,uint64_t id,unsigned flags){
    request.phase=phase;request.id=id;request.flags=flags;
}
extern "C" __declspec(dllexport) BOOL WINAPI Fifa16ReadVarPresentationRequest(var_room::Request* out){
    *out=request;out->tick=GetTickCount64();return TRUE;
}
extern "C" __declspec(dllexport) BOOL WINAPI Fifa16ReadVarCamera(var_room::View* out){
    extra::Camera camera;extra::roomCamera({0,3},0,7200,camera);
    // Reproduce a producer update newer than the start of Present.
    Sleep(35);
    out->tick=GetTickCount64();out->fov=camera.fov;
    memcpy(out->matrix,camera.matrix,sizeof(camera.matrix));return TRUE;
}
BOOL WINAPI DllMain(HINSTANCE,DWORD,LPVOID){return TRUE;}
