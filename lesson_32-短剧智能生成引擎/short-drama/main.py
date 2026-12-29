
import os
import json
import uuid
from datetime import datetime
from typing import List

from agent.common.dtos import RoleDTO
from agent.common.configuration import settings
from agent.chains.pipeline import (TextAnalysis,
                                   SegmentChain,
                                   VisionGenerationChain)
from agent.connector import (llm)
from agent.connector.volcengine_service import VolcengineModelService
volcengine_api_service = VolcengineModelService()

segment_chain = SegmentChain()
analysis_chain = TextAnalysis(llm=llm)
vision_generate_chain = VisionGenerationChain(
    llm=llm,
    volcengine_model_service=volcengine_api_service,
)


LOCAL_KB_ROOT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "local_knowledge_base"
)
if not os.path.exists(LOCAL_KB_ROOT_PATH):
    os.mkdir(LOCAL_KB_ROOT_PATH)




workflow_id = "test123" # 每次创作任务的id，贯穿从剧本生成到完整出片


"""
上传文档，生成两部分内容：
1）生成剧本
2）为剧本中所有的角色设计形象（prompt + 角色图）
"""
def generate_screenplay(
    filepath: str,  # 剧本文件路径
    workflow_id: str 
):
    
    workdir = os.path.join(LOCAL_KB_ROOT_PATH, workflow_id, "content")
    os.makedirs(workdir, exist_ok=True)

    """切分文档"""
    chapter_paragraphs = []
    chapter_paragraphs.extend(segment_chain.chain(filepath))

    """生成剧本"""
    screenplays = []
    documents = []
    for paragraphs in chapter_paragraphs:
        # print(len(paragraphs))
        screenplay = analysis_chain.generate_script(paragraphs, "")
        screenplays.extend(screenplay)
        documents.extend(paragraphs)

    """生成角色描述、固定角色音色"""
    roles_info = analysis_chain.generate_role_info(documents)
    roles = [
        RoleDTO(role=role, description=roles_info[role]["description"],
                prompt=roles_info[role]["prompt"])
        for role in roles_info
    ]
    # 音色存储到本地，不用回传给后端
    role_voices = {
        role: roles_info[role]["voice"]
        for role in roles_info
    }
    workflow_save_dir=os.path.join(LOCAL_KB_ROOT_PATH, workflow_id)
    voice_save_path = os.path.join(workflow_save_dir, "role_voices.json")
    json.dump(role_voices, open(voice_save_path, "w"), ensure_ascii=False)

    return {"screenplays": screenplays, "roles": roles}


"""
为人物角色生成初始形象图
"""
def generate_role_image(
    role_info: dict,
    workflow_id: str,
    image_style: str,
    image_num: int
):
    role_name = role_info["role"]
    workdir = os.path.join(LOCAL_KB_ROOT_PATH, workflow_id,
                           "role_images", role_name)
    os.makedirs(workdir, exist_ok=True)

    images = []
    for i in range(image_num):
        image_id = str(i+1)
        image_save_path = os.path.join(workdir, image_id+".jpg")
        prompt = f'{image_style}, {role_info["prompt"]}'
        # print(f"生成第{str(i+1)}张图片", image_save_path)
        vision_generate_chain.generate_role_image(
            prompt=prompt,
            save_path=image_save_path,
        )
        if os.path.exists(image_save_path):
            # print(f"第{str(i+1)}张图片生成成功")
            images.append(image_save_path)

    return {"images": images}


"""
将剧本细化成分镜
"""
def generate_storyboard(
    script: str,
):
    result = analysis_chain.split_storyboard([script])[0]
    storyboards = result["storyboards"][:2]
    return storyboards


"""
生成分镜图
"""
def generate_storyboard_image(
    storyboard_id: str, # 分镜id
    storyboard: str, # 分镜描述
    roles: List[dict], # 所有角色信息
    workflow_id: str,
    image_style: str="赛博朋克", # 分镜图风格
):
    roles_info = {
        role_info["role"]: role_info["image"]
        for role_info in roles
    }

    workdir = os.path.join(LOCAL_KB_ROOT_PATH, workflow_id, storyboard_id)
    os.makedirs(workdir, exist_ok=True)

    image_path = vision_generate_chain.generate_storyboard_image(
        storyboard=storyboard,
        roles=roles_info,
        workdir=workdir,
        style=image_style,
    )

    return image_path       # 返回分镜图保存地址


"""
生成分镜视频
"""
def generate_storyboard_video(
    storyboard_id: str, # 分镜id
    storyboard: str, # 分镜描述
    roles: List[dict], # 所有角色信息
    workflow_id: str,
    video_style: str="赛博朋克", # 分镜视频风格
    voice_type: str="磁性男声", # 旁白风格
):
    roles_info = {
        role_info["role"]: role_info["image"]
        for role_info in roles
    }

    workdir = os.path.join(LOCAL_KB_ROOT_PATH, workflow_id, storyboard_id)

    video_save_path, narration, p_voice_type = vision_generate_chain.generate_storyboard_video(
        storyboard=storyboard,
        roles=roles_info,
        workdir=workdir,
        style=video_style,
    )
    final_video_save_path = vision_generate_chain.merge_storyboard_video_and_narration(
        video_path=video_save_path,
        narration=narration,
        voice_type=p_voice_type if p_voice_type else voice_type
    )

    return final_video_save_path    # 返回分镜视频保存地址


"""
合成最终视频
"""
def merge_video_task(storyboard_ids: List[str],
                      workdir: str,
                      voice_type: str):
    
    merged_video_path = vision_generate_chain.merge_final_video(
        storyboard_ids,
        workdir=workdir,
        voice_type=voice_type
    )

    return merged_video_path    # 返回最终视频保存地址
