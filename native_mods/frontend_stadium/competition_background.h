#pragma once
#include "menu_page.h"
#include <cstdint>
#include <cstring>

namespace frontend_stadium {
inline unsigned competitionScope(PageKind page){
    return page==PageKind::TeamSelect?1u:page==PageKind::PreMatch?2u:0u;
}
inline bool competitionParameter(const char* value){
    constexpr char prefix[]="server16_comp_";
    if(!value||std::strncmp(value,prefix,sizeof(prefix)-1))return false;
    for(unsigned i=sizeof(prefix)-1;i<sizeof(prefix)-1+24;++i)
        if(!((value[i]>='0'&&value[i]<='9')||(value[i]>='a'&&value[i]<='f')))return false;
    return value[sizeof(prefix)-1+24]==0;
}
struct CompetitionPacket {
    unsigned pid=0,scope=0,home=0,away=0;
    bool enabled=false,fileExists=false;
    char parameter[64]{};
};
inline bool competitionAccepted(const CompetitionPacket& value,unsigned pid,PageKind page,unsigned home,unsigned away){
    return value.enabled&&value.fileExists&&value.pid==pid&&value.scope==competitionScope(page)&&value.scope&&
        home&&away&&home<10000000&&away<10000000&&value.home==home&&value.away==away&&competitionParameter(value.parameter);
}
// Only a completed native factory application acknowledges a route. A queued
// request can be discarded when the view changes, so retry it at bounded rate.
struct CompetitionRefresh {
    unsigned scope=0;
    bool owned=false;
    char parameter[64]{};
    uint64_t retryAt=0;
    bool needs(unsigned next,const char* name,uint64_t now){
        const char* desired=name?name:"";
        if(scope==next&&!std::strcmp(parameter,desired))return false;
        if(!owned&&!desired[0]){observed(next,desired);return false;}
        return now>=retryAt;
    }
    void queued(uint64_t now){retryAt=now+500;}
    void observed(unsigned next,const char* name){
        scope=next;owned=name&&name[0];
        const auto size=name?std::strlen(name):0;
        if(size<sizeof(parameter)){if(size)std::memcpy(parameter,name,size);parameter[size]=0;}
        else parameter[0]=0;
        retryAt=0;
    }
};
}
