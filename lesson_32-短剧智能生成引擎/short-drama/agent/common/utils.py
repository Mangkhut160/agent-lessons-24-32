import os
import re
import base64
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

import nltk
nltk.data.path = [os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "nltk_data")] \
                + nltk.data.path


from typing import (
    List,
    Callable,
    Generator,
    Dict,
    TypedDict,
    TypeVar
)


import logging
import logging.config
from logging.config import fileConfig
logging.config.fileConfig('./conf/log.cfg')

logger = logging.getLogger()


def run_in_thread_pool(
        func: Callable,
        params: List[Dict] = [],
) -> Generator:
    '''
    在线程池中批量运行任务，并将运行结果以生成器的形式返回。
    请确保任务中的所有操作是线程安全的，任务函数请全部使用关键字参数。
    '''
    tasks = []
    with ThreadPoolExecutor() as pool:
        for kwargs in params:
            thread = pool.submit(func, **kwargs)
            tasks.append(thread)

        for obj in as_completed(tasks):
            yield obj.result()


def image_to_base64(file_path):
    with open(file_path, "rb") as image_file:
        base64_bytes = base64.b64encode(image_file.read())  # 读取二进制数据并编码为base64字节串
        base64_string = base64_bytes.decode('utf-8')         # 转换为UTF-8字符串
    return base64_string


def write_image(image_url, save_path: str):
    """
        下载图片并保存到指定路径

        :param url: 图片的URL
        :param save_path: 保存路径（包含文件名）
        """
    try:
        # 发送HTTP GET请求
        response = requests.get(image_url, stream=True)
        response.raise_for_status()  # 检查请求是否成功

        # 以二进制写入模式打开文件
        with open(save_path, 'wb') as file:
            for chunk in response.iter_content(1024):
                file.write(chunk)
        print(f"图片已成功下载到: {save_path}")
    except Exception as e:
        print(f"下载图片时出错: {e}")

