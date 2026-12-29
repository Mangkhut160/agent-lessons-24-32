import os, re
import json
import numpy as np
import asyncio
import requests
from pathlib import Path
from datetime import datetime

from dataclasses import dataclass
from typing import List, Tuple, Union, Dict
from moviepy import (TextClip,
                     AudioClip,
                     AudioFileClip,
                     VideoFileClip,
                     concatenate_audioclips,
                     concatenate_videoclips,
                     CompositeVideoClip,
                     CompositeAudioClip)
from langchain_core.documents import Document

from agent.connector.volcengine_service import VOLCENGINE_VOICE_TYPE_MAPPING
from agent.common.dtos import *
from agent.common.prompts import *
from agent.modules.loader import LOADER_MAPPING
from agent.modules.utils import get_loader
from agent.modules.splitter import ChapterSplitter, ParagraphSplitter


@dataclass
class SegmentChain:

    def load(self, file_path: str):

        filename = str(Path(file_path).as_posix())
        ext = os.path.splitext(filename)[-1].lower()

        """根据文件名后缀自动选择Loader"""
        loader_name = ""
        for loader_cls, extensions in LOADER_MAPPING.items():
            if ext in extensions:
                loader_name = loader_cls
                break
        loader_class = get_loader(loader_name)
        params = {
            "file_path": file_path
        }
        if loader_class.__name__ == "TextLoader":
            params["autodetect_encoding"] = True
        docs = loader_class(**params).load()
        return docs

    def split(self, docs: List[Document]):
        # step 1. 根据章节进行切分
        chapter_docs = ChapterSplitter().split_documents(docs)

        # step 2. 对章节内的段落进一步切分
        chapter_paragraphs = []
        for chapter_doc in chapter_docs:
            chapter_paragraphs.append(ParagraphSplitter().split_documents([chapter_doc]))
        return chapter_paragraphs

    def chain(self, file_path: str):
        return self.split(self.load(file_path))


@dataclass
class TextAnalysis:
    llm: None
    script_split_tag: str = '=============场次分割线============='
    highlight_split_tag: str = '=============精彩片段分割线============='
    storyboard_split_tag: str = '=============分镜分割线============='

    def generate_script(self, docs: List[Document], user_prompt: str = ""):
        scripts = []
        for i, doc in enumerate(docs):
            print("generate script {} of {}".format(i + 1, len(docs)))
            res = self.llm.call(system=SPLIT_SCRIPT_SYSTEM,
                                prompt=SPLIT_SCRIPT_PROMPT.format(paragraph=doc.page_content, user_prompt=user_prompt))
            script = res.split("</think>")[-1].split(self.script_split_tag)
            if script:
                # doc.metadata = {"scripts": scripts}
                print(script)
                scripts.extend([s for s in script if s.strip()])
        return scripts

    def generate_role_info(self, docs: List[Document]):
        roles = {}
        for i, doc in enumerate(docs):
            print("generate role description from script {} of {}".format(i + 1, len(docs)))
            res = self.llm.call(system=ROLE_ANALYSIS_SYSTEM,
                                prompt=ROLE_ANALYSIS_PROMPT.format(paragraph=doc.page_content))
            if res:
                for match in re.findall(r'```json\s*([\s\S]*?)\s*```', res):
                    try:
                        parsed_json = json.loads(match.replace("\n", ""))
                        for role in parsed_json:
                            print(role, parsed_json[role], "\n")
                            if role not in roles:
                                roles[role] = parsed_json[role]
                            else:
                                roles[role] += "\n" + parsed_json[role]
                    except json.JSONDecodeError as e:
                        print(f"JSON 解析错误: {e}: ", [match.replace("\n", "")])

        role_descriptions = {}
        for role in roles:
            role_descriptions[role] = self.llm.call(system=ROLE_SUMMARY_SYSTEM,
                                                    prompt=ROLE_SUMMARY_PROMPT.format(context=roles[role])).split(
                "</think>")[-1].strip()
            # For Test
            # break

        # 根据任务描述让大模型设计人物形象
        role_prompt = {
            role: self.llm.call(system=DESIGN_ROLE_IMAGE_SYSTEM,
                                prompt=DESIGN_ROLE_IMAGE_PROMPT.format(
                                    role_description=role_descriptions[role])).split("</think>")[-1]
            for role in role_descriptions
        }
        print("generate role info successfully !")

        # 为每个角色固定一个音色
        role_voice_map = {
            role: self.llm.call(
                system=ROLE_VOICE_CHECK_SYSTEM.format(
                    voice_type_list="、".join(list(VOLCENGINE_VOICE_TYPE_MAPPING.keys()))),
                prompt=ROLE_VOICE_CHECK_PROMPT.format(role_description=role_descriptions[role])
            ).split("</think>")[-1]
            for role in role_descriptions
        }

        return {
            role: {
                "description": role_descriptions[role],
                "prompt": role_prompt[role],
                "voice": role_voice_map[role] if role_voice_map[role] in VOLCENGINE_VOICE_TYPE_MAPPING else "磁性男声"
            }
            for role in role_prompt
        }

    def split_storyboard(self, highlights: List[str]) -> List[Dict]:
        storyboards = []
        for i, highlight in enumerate(highlights):
            if not highlight.strip(): continue
            print("highlight {}".format(i + 1), highlight)
            response = self.llm.call(system=SPLIT_STORYBOARD_SYSTEM,
                                     prompt=SPLIT_STORYBOARD_PROMPT.format(highlight=highlight))
            storyboards.append({
                "highlight": highlight,
                "storyboards": [
                    s.strip()
                    for s in response.split("</think>")[-1].split(self.storyboard_split_tag)
                    if s
                ]
            })
        return storyboards


@dataclass
class VisionGenerationChain:
    llm: None
    volcengine_model_service: None

    def generate_role_image(self, prompt: str, save_path: str):

        """调用在线服务"""
        self.volcengine_model_service.doubao_text2image(prompt=prompt, save_path=save_path)

    def _map_role_of_storyboard(self, storyboard: str, roles: Dict):

        role_names = list(roles.keys())
        response = self.llm.call(system=MAPPING_ROLE_OF_STORYBOARD_SYSTEM,
                                 prompt=MAPPING_ROLE_OF_STORYBOARD_PROMPT.format(roles="、".join(role_names),
                                                                                 storyboard=storyboard)).split(
            "</think>")[-1]
        map_roles = []
        if response and "无" not in response:
            response = response.strip().split("被提及的人员：")[-1]
            for role in response.strip().split("、"):
                if role.strip() in role_names: map_roles.append(role)

        return map_roles

    def _format_storyboard(self, storyboard: str) -> Union[str, StoryboardDTO]:
        storyboard_elements = ["主要人物", "原文段落", "画面描述", "旁白内容"]
        if all(item in storyboard for item in storyboard_elements):
            """结构化分镜信息"""
            try:
                lines = storyboard.strip().split("\n")
                title = lines[0].replace("**", "").strip()
                roles, content, descriptions, narration = "", "", [], ""
                for line in lines[1:]:
                    if "主要人物" in line:
                        roles = line.strip().split("**主要人物**：")
                    elif "原文段落" in line:
                        content = line.strip().split("**原文段落**：")
                    elif "画面描述" in line:
                        continue
                    elif "旁白内容" in line:
                        narration = line.strip().split("**旁白内容**：")[-1]
                    else:
                        descriptions.append(line.strip()[2:])
                return StoryboardDTO(
                    text=storyboard,
                    title=title,
                    roles=roles,
                    content=content,
                    descriptions=descriptions,
                    narration=narration
                )
            except Exception as e:
                print(e)
                return storyboard
        else:
            return storyboard

    def generate_storyboard_image(self, storyboard: str, roles: Dict,
                                  workdir: str, style: str, scale: float):

        # Step 1: 查找分镜中的角色
        map_roles = self._map_role_of_storyboard(storyboard, roles)

        storyboard = self._format_storyboard(storyboard)
        if isinstance(storyboard, StoryboardDTO):
            """若传入的是原内容，则对分镜内容进行结构化：将分镜描述中的画面描述拆出来"""
            storyboard_text = " ".join(storyboard.descriptions)
            prompt = f"{style}风格。{storyboard_text}"
        else:
            """对应用户修改画面内容"""
            prompt = f"{style}风格。{storyboard}"
        print("prompt:", prompt)

        role_image_save_dir = os.path.join(os.path.dirname(workdir), "role_images")

        storyboard_image_save_path = os.path.join(workdir, "storyboard_image.png")

        if map_roles:   # 图生图（有参考图）

            """闭源参考图模型"""
            role_image_path = os.path.join(role_image_save_dir,
                                           map_roles[0],
                                           roles[map_roles[0]])
            print(f"经分析该分镜中的人物形象有：{map_roles}, 参考图路径为 {role_image_path}")

            param = {
                "prompt": prompt,
                "image": role_image_path,
                "save_path": storyboard_image_save_path,
                "size": "1152x864",
                "style": style
            }
            if scale is not None: param["scale"] = scale
            self.volcengine_model_service.visual_image2image(**param)

        else:   # 文生图（没有参考图）
            print("经分析该分镜中的没有初始化的人物形象")

            param = {
                "prompt": prompt,
                "save_path": storyboard_image_save_path,
                "size": "1152x864"
            }
            if scale is not None: param["scale"] = scale
            self.volcengine_model_service.doubao_text2image(**param)

        return storyboard_image_save_path

    def generate_storyboard_video(self,
                                  storyboard: str,
                                  roles: Dict,
                                  workdir: str,
                                  style: str = "赛博朋克",
                                  scale: float = None):
        """Step 1
        根据分镜再次判断分镜包含的角色
        """
        map_roles = self._map_role_of_storyboard(storyboard, roles)

        """Step 2
        根据分镜内容视频生成内容文案
        """
        storyboard = self._format_storyboard(storyboard)

        # 这个接口允许用户输入自定义的分镜画面
        if isinstance(storyboard, StoryboardDTO):
            print("原分镜脚本")
            """若传入的是原内容，则对分镜内容进行结构化：将分镜描述中的画面描述拆出来"""
            storyboard_text = " ".join(storyboard.descriptions)
            narration = storyboard.narration
        else:
            """对应用户修改画面内容"""
            print("修改过的分镜脚本")
            storyboard_text = storyboard
            # 根据用户修改过的画面描述生成旁白
            narration = self.llm.call(
                system=GENERATE_STORYBOARD_NARRATION_SYSTEM,
                prompt=GENERATE_STORYBOARD_NARRATION_PROMPT.format(description=storyboard_text)).split("旁白：")[-1]

        # 调用豆包llm生成子分镜脚本
        response = self.volcengine_model_service.doubao_llm(
            system="",
            prompt=GENERATE_SUB_STORYBOARD_PROMPT.format(storyboard=storyboard_text),
        ).strip()

        """Step 3 拆解分镜脚本内容
        生成首帧图prompt & 分镜视频prompt
        """
        sub_storyboards = []
        first_sub_storyboard_desc = ""
        for i, line in enumerate(response.strip().split("\n")[2:]):

            sub_storyboards.append(
                str(i + 1) + "、"
                + "，".join(line.strip()[1:-1].split("|")[1:])
                + "切换镜头；"
            )
            if i == 0: first_sub_storyboard_desc = style + "，" + line.strip()[1:-1].split("|")[4]

        voice_type = None
    
        sub_storyboard_prompt = f"视频风格：{style}。画面高清无损。\n" + "\n".join(sub_storyboards)
        print("分镜脚本prompt: ", sub_storyboard_prompt)
        print("首帧prompt：", first_sub_storyboard_desc)

        """Step 4
        根据角色参考图生成第一个子分镜画面
        """
        role_image_save_dir = os.path.join(os.path.dirname(workdir), "role_images")
        first_frame_image_save_path = os.path.join(workdir, "first_frame.png")
        if map_roles:
            print("经分析该分镜中的人物形象有：", map_roles)
            role_image_path = os.path.join(role_image_save_dir,
                                           map_roles[0],
                                           roles[map_roles[0]])
            param = {
                "prompt": first_sub_storyboard_desc,
                "image": role_image_path,
                "save_path": first_frame_image_save_path,
                "size": "1152x864",
                "style": style
            }
            print(param)
            self.volcengine_model_service.visual_image2image(**param)

        else:
            param = {
                "prompt": first_sub_storyboard_desc,
                "save_path": first_frame_image_save_path,
                "size": "1152x864"
            }
            self.volcengine_model_service.doubao_text2image(**param)

        """Step 5
        以第一个子分镜画面作为首帧，生成视频
        """
        print("开始生成视频")
        video_save_path = os.path.join(workdir, "storyboard_video.mp4")

        # 火山引擎豆包视频生成服务
        self.volcengine_model_service.doubao_generate_video(
            model="doubao-seedance-1-0-pro-250528",
            prompt=sub_storyboard_prompt,
            save_path=video_save_path,
            image=first_frame_image_save_path
        )

        # 将旁白/对白也存起来
        narration_save_path = os.path.join(workdir, "narration.txt")
        with open(narration_save_path, "w") as fw:
            fw.write(narration)

        return video_save_path, narration, voice_type

    def _split_narration(self, narration: str):
        pattern = r'([。！？；，\.\!\?;,]|\s+)'
        sentences = re.split(pattern, narration)

        # 将标点符号与句子重新组合
        result = []
        for i in range(0, len(sentences) - 1, 2):
            sentence = sentences[i].strip()
            if sentence:
                result.append(sentence)
        return result

    def merge_storyboard_video_and_narration(self,
                                             video_path: str,
                                             narration: str,
                                             voice_type: str = "磁性男声"):
        """
        生成旁白音效，融合视频、配音和字幕
        voice_style: 磁性男声、甜美女声、童趣男孩、可爱女孩、成熟女声、活泼女声
        """
        BEGIN_EMPTY_AUDIO_TIME = 0.5  # 视频开头空出一段时间，再接旁白，单位（秒）
        PERIOD_EMPTY_AUDIO_TIME = 0.2  # 旁白片段的间歇时间，单位（秒）

        narration_periods = self._split_narration(narration)

        audio_save_path_list = []
        for i, narration_period in enumerate(narration_periods):
            print(i + 1, narration_period)
            p_audio_save_path = os.path.join(os.path.dirname(video_path), f"narration_audio_{str(i + 1)}.mp3")
            audio_save_path_list.append(p_audio_save_path)
            asyncio.run(self.volcengine_model_service.doubao_tts(prompt=narration_period,
                                                                 save_path=p_audio_save_path,
                                                                 voice_type=voice_type))

        video = VideoFileClip(video_path)

        # 旁白长度不能超过视频长度（视频开头留空0.5s再接旁白）
        audios = [AudioFileClip(f) for f in audio_save_path_list]
        tot_audio_duration, saved_audio_num = BEGIN_EMPTY_AUDIO_TIME, 0
        for i, audio in enumerate(audios):
            tot_audio_duration += audio.duration
            # print(i, audio.duration, tot_audio_duration)
            if i > 0: tot_audio_duration += PERIOD_EMPTY_AUDIO_TIME  # 每个旁白片段直接留白
            if tot_audio_duration > video.duration:
                break
            else:
                saved_audio_num += 1
        audios = audios[:saved_audio_num]
        print("最终需要融合的audio数量：", len(audios))

        # 视频和音频融合、添加旁白
        begin_sub_video = video.subclipped(0, BEGIN_EMPTY_AUDIO_TIME)  # 开头留空
        sub_video_begin_time = BEGIN_EMPTY_AUDIO_TIME
        merged_video_list = []
        for i, tmp_audio in enumerate(audios):
            sub_video_end_time = sub_video_begin_time + tmp_audio.duration + PERIOD_EMPTY_AUDIO_TIME
            # sub_video_end_time = sub_video_begin_time + tmp_audio.duration
            tmp_sub_video = video.subclipped(sub_video_begin_time, sub_video_end_time)
            tmp_sub_video = tmp_sub_video.subclipped(0, tmp_audio.duration)

            tmp_sub_video = tmp_sub_video.with_audio(tmp_audio)
            txt_clip = TextClip(
                font="resources/fonts/SimSun.ttf",
                text=narration_periods[i],
                font_size=50,
                color='yellow'
            )
            y_position = video.size[1] - txt_clip.size[1] - 100
            txt_clip = txt_clip.with_duration(tmp_audio.duration).with_position(('center', y_position))
            # ('center', 'bottom')

            tmp_sub_video = CompositeVideoClip([tmp_sub_video, txt_clip])
            merged_video_list.append(tmp_sub_video)

            sub_video_begin_time = sub_video_end_time

        end_sub_video = video.subclipped(sub_video_begin_time)
        begin_sub_video = CompositeVideoClip([begin_sub_video, TextClip(
            font="resources/fonts/SimSun.ttf",
            text="",
            font_size=50,
            color='yellow'
        ).with_duration(0)])
        end_sub_video = CompositeVideoClip([end_sub_video, TextClip(
            font="resources/fonts/SimSun.ttf",
            text="",
            font_size=50,
            color='yellow'
        ).with_duration(0)])
        final_video = concatenate_videoclips([begin_sub_video] + merged_video_list + [end_sub_video])
        final_video_path = os.path.join(
            os.path.dirname(video_path),
            "final_storyboard_video.mp4"
        )
        final_video.write_videofile(
            final_video_path,
            codec="libx264",
            audio_codec="aac",
        )
        return final_video_path

    def _merge_bgm(self, storyboard_video_paths: List[str],
                   workdir: str):

        # 合并所有分镜视频并配bgm
        v_list = []
        for v_path in storyboard_video_paths:
            v_list.append(VideoFileClip(v_path))
        final_video = concatenate_videoclips(v_list)

        original_audio = final_video.audio
        bgm = AudioFileClip("resources/bgm/夜风之歌.mp3")
        iter = int(original_audio.duration // bgm.duration)
        left_duration = original_audio.duration - bgm.duration * iter
        f_bgm = concatenate_audioclips([bgm for j in range(iter)] + [bgm.subclipped(0, left_duration)])

        combined_audio = CompositeAudioClip([original_audio, f_bgm])  # 叠加音频

        video_with_bgm = final_video.with_audio(combined_audio)

        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        video_save_path = os.path.join(workdir, f"final_video_wi_bgm_{timestamp}.mp4")
        video_with_bgm.write_videofile(
            video_save_path,
            codec="libx264",
            audio_codec="aac",
        )
        return video_save_path

    def merge_final_video(self,
                          storyboard_ids: List[str],
                          workdir: str,
                          voice_type: str = "磁性男声",):

        storyboard_video_paths = []

        for i, storyboard_id in enumerate(storyboard_ids):
            storyboard_video_path = os.path.join(workdir, storyboard_id, "final_storyboard_video.mp4")
            storyboard_video_paths.append(storyboard_video_path)

        return self._merge_bgm(storyboard_video_paths, workdir)
