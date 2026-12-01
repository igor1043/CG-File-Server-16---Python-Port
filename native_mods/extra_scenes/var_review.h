#pragma once
#include <cstdint>
#include <cstring>

namespace extra {
enum class VarIncident { None, Penalty, RedCard, YellowCard };
inline VarIncident varIncident(const char* graph){
    if(!graph)return VarIncident::None;
    for(const auto* name:{"package_foul_referee_point_penalty","package_foul_referee_approach_pk","emotion_foul_pk",
                         "package_penalty_setup","package_penalty_setup_filler","package_setpiece_penaltykick"})
        if(!std::strcmp(graph,name))return VarIncident::Penalty;
    for(const auto* name:{"package_show_card_conten_red_react","package_show_card_red_reaction",
                         "package_show_card_red_replay","package_show_delayed_card_red_reaction",
                         "package_show_delayed_card_red_replay"})
        if(!std::strcmp(graph,name))return VarIncident::RedCard;
    for(const auto* name:{"package_show_card_conten_yellow_react","package_show_card_yellow_reaction",
                         "package_show_delayed_card_yellow_reaction"})
        if(!std::strcmp(graph,name))return VarIncident::YellowCard;
    return VarIncident::None;
}
inline unsigned varIncidentChance(VarIncident event,unsigned normal,unsigned penalty){
    return event==VarIncident::Penalty?penalty:normal;
}
inline bool penaltySetupCamera(int phase,bool replay,const char* camera,bool penalty){
    if(phase!=7||replay||!camera||!penalty)return false;
    constexpr char prefix[]="penaltykickcamera";
    for(unsigned i=0;i<sizeof(prefix)-1;++i){
        const char c=camera[i];
        if((c>='A'&&c<='Z'?c-'A'+'a':c)!=prefix[i])return false;
    }
    return camera[sizeof(prefix)-1]==0||camera[sizeof(prefix)-1]==' ';
}
class VarReviewCut {
    uint64_t fixture_=0,armed_=0,start_=0,liveSince_=0;
    VarIncident incident_=VarIncident::None;
    bool used_=false,shown_=false;
public:
    VarIncident incident() const{return incident_;}
    bool active() const{return start_!=0;}
    bool deciding(uint64_t fixture,VarIncident event=VarIncident::None) const{
        return fixture!=fixture_||(!used_&&!armed_)||
            (event==VarIncident::Penalty&&incident_!=VarIncident::Penalty&&!shown_);
    }
    bool recording(uint64_t now) const{return !used_&&armed_&&now>=armed_&&now-armed_<=18000;}
    uint64_t elapsed(uint64_t now) const{return start_&&now>=start_?now-start_:0;}
    bool offer(uint64_t fixture,VarIncident event,bool match,bool live,bool safe,bool ready,uint64_t now,unsigned duration,bool selected=true){
        if(!match||!fixture){*this={};return false;}
        if(fixture_!=fixture){*this={};fixture_=fixture;}
        if(live){
            start_=armed_=0;incident_=VarIncident::None;
            if(!liveSince_)liveSince_=now;
            if(now-liveSince_>=1000)used_=shown_=false;
            return false;
        }
        liveSince_=0;
        if(event==VarIncident::Penalty&&incident_!=VarIncident::Penalty&&!shown_){
            used_=false;armed_=0;
        }
        if(!used_&&event!=VarIncident::None&&!armed_){
            incident_=event;armed_=now;
            if(!selected){used_=true;return false;}
        }
        if(active()){
            if(!safe||!ready||now<start_||now-start_>=duration)start_=0;
            return active();
        }
        return recording(now)&&safe&&ready;
    }
    void applied(uint64_t now){if(!start_)start_=now;used_=shown_=true;}
    void stop(){start_=0;used_=true;}
};
}
