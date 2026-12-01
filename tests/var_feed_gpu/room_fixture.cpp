#define NOMINMAX
#include <windows.h>
#include "../../common/var_room_api.h"

static unsigned flags=0;
extern "C" __declspec(dllexport) void WINAPI SetEligibility(unsigned value){flags=value;}
extern "C" __declspec(dllexport) BOOL WINAPI Fifa16ReadVarRoom(var_room::Ready* out){
    out->scene=1;out->tick=GetTickCount64();out->flags=flags;return TRUE;
}
BOOL WINAPI DllMain(HINSTANCE,DWORD,LPVOID){return TRUE;}
