#pragma once

namespace var_feed {
class RoomAssets {
    ComPtr<ID3D11Device> owner;
    static uint32_t number(const uint8_t* bytes){uint32_t n=0;memcpy(&n,bytes,4);return n;}
    static bool read(const wchar_t* path,std::vector<uint8_t>& bytes){
        FILE* file=nullptr;if(_wfopen_s(&file,path,L"rb")||!file)return false;
        _fseeki64(file,0,SEEK_END);const auto size=_ftelli64(file);_fseeki64(file,0,SEEK_SET);
        bool valid=size>=32&&size<=32*1024*1024;
        if(valid){
            try{bytes.resize(static_cast<size_t>(size));}
            catch(...){fclose(file);return false;}
            valid=fread(bytes.data(),1,bytes.size(),file)==bytes.size()&&!memcmp(bytes.data(),"RX3l",4)&&
                number(bytes.data()+8)==bytes.size();
        }
        fclose(file);return valid;
    }
    struct Section {const uint8_t* data=nullptr;size_t size=0;};
    static Section section(const std::vector<uint8_t>& bytes,uint32_t type){
        const auto count=number(bytes.data()+12);
        if(!count||count>128||16+size_t(count)*16>bytes.size())return {};
        Section found;
        for(uint32_t i=0;i<count;++i){
            const auto* row=bytes.data()+16+size_t(i)*16;
            const size_t offset=number(row+4),size=number(row+8);
            if(offset<16+size_t(count)*16||size<4||offset>bytes.size()||size>bytes.size()-offset)return {};
            if(number(row)==type&&!found.data)found={bytes.data()+offset,size};
        }
        return found;
    }
public:
    ComPtr<ID3D11Buffer> vertices,indices;
    ComPtr<ID3D11Texture2D> atlas;
    ComPtr<ID3D11ShaderResourceView> view;
    UINT indexCount=0;
    bool loaded(ID3D11Device* device)const{return owner.Get()==device&&vertices&&indices&&atlas&&view;}
    bool load(ID3D11Device* device,const wchar_t* modelPath,const wchar_t* texturePath){
        if(loaded(device))return true;
        std::vector<uint8_t> model,texture;
        if(!read(modelPath,model)||!read(texturePath,texture))return false;
        const auto vb=section(model,0x00587AA1),ib=section(model,0x005878F4),image=section(texture,0x7A0B60DA);
        if(vb.size<16||ib.size<16||image.size<32)return false;
        const UINT vertexCount=number(vb.data+4),vertexStride=number(vb.data+8),count=number(ib.data+4);
        if(!vertexCount||vertexCount>65535||vertexStride!=20||size_t(vertexCount)*20>vb.size-16||
           count<60000||count>300000||count%3||number(ib.data+8)!=2||size_t(count)*2>ib.size-16||image.data[5]!=2)return false;
        for(UINT i=0;i<count;++i){uint16_t index=0;memcpy(&index,ib.data+16+size_t(i)*2,2);if(index>=vertexCount)return false;}
        uint16_t dimensions[4]{};memcpy(dimensions,image.data+8,sizeof(dimensions));
        if(dimensions[0]!=4096||dimensions[1]!=4096||dimensions[2]!=1||dimensions[3]<3||dimensions[3]>13)return false;
        std::vector<D3D11_SUBRESOURCE_DATA> levels(dimensions[3]);size_t at=16;
        UINT w=4096,h=4096;
        for(auto& level:levels){
            if(at>image.size||image.size-at<16)return false;
            const UINT pitch=number(image.data+at),rows=number(image.data+at+4),size=number(image.data+at+8);
            if(pitch!=((w+3)/4)*16||rows!=(h+3)/4||size!=pitch*rows||size>image.size-at-16)return false;
            level.pSysMem=image.data+at+16;level.SysMemPitch=pitch;at+=16+size;
            w=(std::max)(1u,w/2);h=(std::max)(1u,h/2);
        }
        ComPtr<ID3D11Buffer> newVertices,newIndices;
        D3D11_BUFFER_DESC buffer{};buffer.ByteWidth=vertexCount*20;buffer.BindFlags=D3D11_BIND_VERTEX_BUFFER;
        D3D11_SUBRESOURCE_DATA initial{};initial.pSysMem=vb.data+16;
        if(FAILED(device->CreateBuffer(&buffer,&initial,&newVertices)))return false;
        buffer.ByteWidth=count*2;buffer.BindFlags=D3D11_BIND_INDEX_BUFFER;initial.pSysMem=ib.data+16;
        if(FAILED(device->CreateBuffer(&buffer,&initial,&newIndices)))return false;
        D3D11_TEXTURE2D_DESC desc{};desc.Width=desc.Height=4096;desc.ArraySize=1;desc.MipLevels=dimensions[3];
        desc.Format=DXGI_FORMAT_BC3_UNORM;desc.SampleDesc.Count=1;desc.BindFlags=D3D11_BIND_SHADER_RESOURCE;
        ComPtr<ID3D11Texture2D> newAtlas;ComPtr<ID3D11ShaderResourceView> newView;
        if(FAILED(device->CreateTexture2D(&desc,levels.data(),&newAtlas)))return false;
        D3D11_SHADER_RESOURCE_VIEW_DESC srv{};srv.Format=desc.Format;srv.ViewDimension=D3D11_SRV_DIMENSION_TEXTURE2D;
        srv.Texture2D.MipLevels=3;
        if(FAILED(device->CreateShaderResourceView(newAtlas.Get(),&srv,&newView)))return false;
        vertices=newVertices;indices=newIndices;atlas=newAtlas;view=newView;indexCount=count;owner=device;
        return true;
    }
};
}
