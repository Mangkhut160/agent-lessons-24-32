from dataclasses import dataclass
import websockets
import time
from datetime import datetime
import uuid
import json
import gzip
from openai import OpenAI

import tos
from volcenginesdkarkruntime import Ark
from volcengine.visual.VisualService import VisualService

from agent.common.utils import write_image, image_to_base64

########################################
#      以下参数需要配置成自己的账号信息     #
########################################

# 火山引擎AK、SK、API_KEY
VOLCENGINE_AK = ""
VOLCENGINE_SK = ""
VOLCENGINE_API_KEY = ""

# 火山引擎对象存储桶名称
BUCKET_NAME = ""

# 豆包tts服务的appid、token
DOUBAO_TTS_APPID = ""
DOUBAO_TTS_TOKEN = ""

########################################
#      以上参数需要配置成自己的账号信息     #
########################################


IMAGE_STYLIZATION_KEY_INFO = {
    "赛博朋克": {
        "req_key": "img2img_comic_style_usage",
        "sub_req_key": "img2img_comic_style_future"
    }
}



@dataclass
class VolcengineObjectStorage:

    """https://www.volcengine.com/docs/6349/92785"""

    endpoint = "tos-cn-beijing.volces.com"
    region = "cn-beijing"
    bucket_name = BUCKET_NAME 

    """# 将本地文件上传到目标桶中"""
    def upload_file(self, file_path, obj_name):
        try:
            client = tos.TosClientV2(VOLCENGINE_AK, VOLCENGINE_SK, self.endpoint, self.region)
            # file_name为本地文件的完整路径。
            client.put_object_from_file(self.bucket_name, obj_name, file_path)
        except tos.exceptions.TosClientError as e:
            # 操作失败，捕获客户端异常，一般情况为非法请求参数或网络异常
            print('fail with client error, message:{}, cause: {}'.format(e.message, e.cause))
        except tos.exceptions.TosServerError as e:
            # 操作失败，捕获服务端异常，可从返回信息中获取详细错误信息
            print('fail with server error, code: {}'.format(e.code))
            # request id 可定位具体问题，强烈建议日志中保存
            print('error with request id: {}'.format(e.request_id))
            print('error with message: {}'.format(e.message))
            print('error with http code: {}'.format(e.status_code))
            print('error with ec: {}'.format(e.ec))
            print('error with request url: {}'.format(e.request_url))
        except Exception as e:
            print('fail with unknown error: {}'.format(e))

    def get_url(self, obj_name):
        return f"https://{self.bucket_name}.{self.endpoint}/{obj_name}"

    def download_file(self, save_path, obj_name, mode="url"):

        if mode == "url":
            # download url: https://{bucketname}.{endpoint}/{objectkey}
            url = f"https://{self.bucket_name}.{self.endpoint}/{obj_name}"
            write_image(url, save_path)
        elif mode == "sdk":
            try:
                client = tos.TosClientV2(VOLCENGINE_AK, VOLCENGINE_SK, self.endpoint, self.region)
                # file_name为本地文件的完整路径。
                client.put_object_from_file(self.bucket_name, obj_name, save_path)
            except tos.exceptions.TosClientError as e:
                # 操作失败，捕获客户端异常，一般情况为非法请求参数或网络异常
                print('fail with client error, message:{}, cause: {}'.format(e.message, e.cause))
            except tos.exceptions.TosServerError as e:
                # 操作失败，捕获服务端异常，可从返回信息中获取详细错误信息
                print('fail with server error, code: {}'.format(e.code))
                # request id 可定位具体问题，强烈建议日志中保存
                print('error with request id: {}'.format(e.request_id))
                print('error with message: {}'.format(e.message))
                print('error with http code: {}'.format(e.status_code))
                print('error with ec: {}'.format(e.ec))
                print('error with request url: {}'.format(e.request_url))
            except Exception as e:
                print('fail with unknown error: {}'.format(e))


VOLCENGINE_VISUAL_INTELLIGENT_DRAWING_FORM_MAPPING = {

    # 图生图3.0
    # https://www.volcengine.com/docs/85128/1602212
    "i2i_portrait_photo": {
        "req_key": "i2i_portrait_photo",
        "image_input": "https://图片1.png",
        "prompt": "演唱会现场的合照，闪光灯拍摄",
        "gpen": 0.4,
        "skin": 0.3,
        "skin_unifi": 0,
        "width": 1024,
        "height": 1024,
        "gen_mode": "creative",
        "seed": -1,
        "return_url": True
    }
}

VOLCENGINE_VOICE_TYPE_MAPPING = {
    "磁性男声": "zh_male_jieshuonansheng_mars_bigtts",  # 磁性解说男声/Morgan
    "甜美女声": "zh_female_tianmeixiaoyuan_moon_bigtts",
    "童趣男孩": "zh_male_tiancaitongsheng_mars_bigtts",
    "可爱女孩": "ICL_zh_female_keainvsheng_tob",
    "成熟女声": "ICL_zh_female_chengshujiejie_tob",
    "活泼女声": "ICL_zh_female_huopodiaoman_tob",
    "阳光青年": "zh_male_yangguangqingnian_moon_bigtts"
}


@dataclass
class VolcengineModelService:

    api_key: str = VOLCENGINE_API_KEY       # 填入自己的火山引擎api_key
    tos: VolcengineObjectStorage = VolcengineObjectStorage()

    def doubao_llm(self,
                   system: str,
                   prompt: str,
                   model: str="doubao-1-5-lite-32k-250115",
                   stream: bool = False):

        client = OpenAI(
            base_url="https://ark.cn-beijing.volces.com/api/v3",
            api_key=self.api_key,
        )
        if stream:
            stream = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                stream=True,
            )
            return stream   # return a generator

        else:
            completion = client.chat.completions.create(
                # 指定您创建的方舟推理接入点 ID，此处已帮您修改为您的推理接入点 ID
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                stream=False
            )
            return completion.choices[0].message.content

    def doubao_text2image(self,
                   prompt: str,
                   model: str="doubao-seedream-3-0-t2i-250415",
                   save_path: str="",
                   size: str="720x1280",
                   scale: float=None):
        client = Ark(
            base_url="https://ark.cn-beijing.volces.com/api/v3",
            api_key=self.api_key,
        )

        guidance_scale = 10 * scale if scale and 0. < scale < 1.0 else 2.5   # 取值范围：[1, 10] 之间的浮点数, 默认值2.5
        imagesResponse = client.images.generate(
            model=model,
            prompt=prompt,
            watermark=False,
            size=size,
            guidance_scale=guidance_scale
        )

        image_url = imagesResponse.data[0].url
        write_image(image_url, save_path)

    def doubao_generate_video(self,
                              model: str,
                              prompt: str,
                              save_path: str = "",
                              ratio: str="adaptive",  # 生成视频的宽高比例
                              resolution: str="1080p",          # 分辨率：480p、720p、1080p
                              duration: int=10,            # 视频长度：5、10
                              framepersecond: int=24,      # 帧率: 16、24
                              image: str = None
                              ):
        """
        1. 接口参数说明：https://www.volcengine.com/docs/82379/1520757
        2. API调用示例：https://www.volcengine.com/docs/82379/1366799
        """
        client = Ark(
            base_url="https://ark.cn-beijing.volces.com/api/v3",
            api_key=self.api_key,
        )

        prompt += f" --rs {resolution} --rt {ratio} --dur {str(duration)} --fps {str(framepersecond)}"
        content = [
                {
                    "type": "text",
                    "text": prompt
                }
            ]
        if image is not None:   # 有首帧参考图
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            image_obj_name = f"{timestamp}.jpg"
            self.tos.upload_file(file_path=image,
                                 obj_name=image_obj_name)
            image_url = self.tos.get_url(obj_name=image_obj_name)
            content.append({
                    "type": "image_url",
                    "image_url": {
                        # "url": "data:image/jpg;base64,"+image_to_base64(image)
                        "url": image_url
                    }
                })

        create_result = client.content_generation.tasks.create(
            model=model,        # 模型的Model ID
            content=content
        )
        task_id = create_result.id

        while True:
            get_result = client.content_generation.tasks.get(task_id=task_id)
            status = get_result.status
            if status == "succeeded":
                print("----- task succeeded -----")
                print(get_result)
                video_url = get_result.content.video_url
                write_image(video_url, save_path)
                break
            elif status == "failed":
                print("----- task failed -----")
                print(f"Error: {get_result.error}")
                break
            else:
                print(f"Current status: {status}, Retrying after 10 seconds...")
                time.sleep(10)

    def _parse_response(self, res, file):
        print("--------------------------- response ---------------------------")
        # print(f"response raw bytes: {res}")
        protocol_version = res[0] >> 4
        header_size = res[0] & 0x0f
        message_type = res[1] >> 4
        message_type_specific_flags = res[1] & 0x0f
        serialization_method = res[2] >> 4
        message_compression = res[2] & 0x0f
        reserved = res[3]
        header_extensions = res[4:header_size * 4]
        payload = res[header_size * 4:]
        if header_size != 1:
            print(f"           Header extensions: {header_extensions}")
        if message_type == 0xb:  # audio-only server response
            if message_type_specific_flags == 0:  # no sequence number as ACK
                print("                Payload size: 0")
                return False
            else:
                sequence_number = int.from_bytes(payload[:4], "big", signed=True)
                payload_size = int.from_bytes(payload[4:8], "big", signed=False)
                payload = payload[8:]
                print(f"             Sequence number: {sequence_number}")
                print(f"                Payload size: {payload_size} bytes")
            file.write(payload)
            if sequence_number < 0:
                return True
            else:
                return False
        elif message_type == 0xf:
            code = int.from_bytes(payload[:4], "big", signed=False)
            msg_size = int.from_bytes(payload[4:8], "big", signed=False)
            error_msg = payload[8:]
            if message_compression == 1:
                error_msg = gzip.decompress(error_msg)
            error_msg = str(error_msg, "utf-8")
            return True
        elif message_type == 0xc:
            msg_size = int.from_bytes(payload[:4], "big", signed=False)
            payload = payload[4:]
            if message_compression == 1:
                payload = gzip.decompress(payload)
            print(f"            Frontend message: {payload}")
        else:
            print("undefined message type!")
            return True

    async def doubao_tts(self, prompt: str, save_path: str, voice_type: str="磁性男声"):

        """
        https://www.volcengine.com/docs/6561/1257584
        音色列表：https://www.volcengine.com/docs/6561/1257544
        """

        default_header = bytearray(b'\x11\x10\x11\x00')
        appid = DOUBAO_TTS_APPID
        token = DOUBAO_TTS_TOKEN
        cluster = "volcano_tts"
        host = "openspeech.bytedance.com"
        api_url = f"wss://{host}/api/v1/tts/ws_binary"

        query_request_json = {
            "app": {
                "appid": appid,
                "token": token,
                "cluster": cluster
            },
            "user": {
                "uid": "bigc-mm"
            },
            "audio": {
                "voice_type": VOLCENGINE_VOICE_TYPE_MAPPING[voice_type],
                "encoding": "mp3",
                "speed_ratio": 1.0,
                "volume_ratio": 1.0,
                "pitch_ratio": 1.0,
            },
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": prompt,
                "text_type": "plain",
                "operation": "query"
            }
        }

        payload_bytes = str.encode(json.dumps(query_request_json))
        payload_bytes = gzip.compress(payload_bytes)  # if no compression, comment this line
        full_client_request = bytearray(default_header)
        full_client_request.extend((len(payload_bytes)).to_bytes(4, 'big'))  # payload size(4 bytes)
        full_client_request.extend(payload_bytes)  # payload
        file_to_save = open(save_path, "wb")
        header = {"Authorization": f"Bearer; {token}"}
        async with websockets.connect(api_url, extra_headers=header, ping_interval=None) as ws:
            """pip install websockets==11.0.3 """
            await ws.send(full_client_request)
            res = await ws.recv()
            self._parse_response(res, file_to_save)
            file_to_save.close()
            print("\nclosing the connection...")

    def visual_image2image(self,
                           prompt: str,
                           image: str,
                           model: str = "i2i_portrait_photo",
                           save_path: str = "",
                           size: str = "1152x864",
                           scale: float = None,
                           style: str = None
                           ):
        """
        本接口使用火山引擎sdk调用，通过pip安装：pip install --user volcengine
        通过model参数路由到特定场景的模型，对应的接口参数配置来自官方文档，例如：https://www.volcengine.com/docs/6791/1361423
        """

        visual_service = VisualService()
        visual_service.set_ak(VOLCENGINE_AK)
        visual_service.set_sk(VOLCENGINE_SK)

        model_name = model if model in VOLCENGINE_VISUAL_INTELLIGENT_DRAWING_FORM_MAPPING else "high_aes_ip_v20"
        form = VOLCENGINE_VISUAL_INTELLIGENT_DRAWING_FORM_MAPPING[model_name]

        form["prompt"] = prompt
        if "binary_data_base64" in form:
            image_base64 = image_to_base64(image)
            form["binary_data_base64"] = [image_base64]
        elif "image_input" in form:         # for i2i_portrait_photo
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            image_obj_name = f"{timestamp}.jpg"
            self.tos.upload_file(file_path=image,
                                 obj_name=image_obj_name)
            image_url = self.tos.get_url(obj_name=image_obj_name)
            form["image_input"] = image_url

        if scale and 0. < scale < 1.0 and "scale" in form:
            form["scale"] = form["max_scale"] * scale

        width, height = size.split("x")
        if "width" in form and "height" in form:
            form["width"] = int(width)
            form["height"] = int(height)

        resp = visual_service.cv_process(form)
        print(resp)
        if resp["status"] == 10000:
            url = resp["data"]["image_urls"][0]
            write_image(url, save_path)
