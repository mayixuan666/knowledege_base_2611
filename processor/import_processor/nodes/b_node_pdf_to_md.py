import json
import logging
import time
import zipfile

from pathlib import Path

import requests

from config.mineru_config import mineru_config
from processor.import_processor.base import BaseNode, setup_logging
from processor.import_processor.exceptions import StateFieldError, FileProcessingError, PdfConversionError
from processor.import_processor.state import ImportGraphState


class NodePDFToMD(BaseNode):
    """
    PDF 转 Markdown 节点：PDF结构化解析
    """

    name = "node_pdf_to_md"

    def process(self, state: ImportGraphState):
        logging.info(f"{self.name}节点开始执行...")

        # 1.检查和获取相关参数
        pdf_path_obj,output_dir_obj = self._step_1_validate_paths(state)

        # 2.获取上传链接并上传文件到mineru服务器
        zip_url = self._step_2_upload_and_poll(pdf_path_obj)
        print(f"已经获得下载url{zip_url}")

        # 3.下载zip压缩文件并解压改名
        md_path = self._step_3_download_and_extract(zip_url, output_dir_obj, pdf_path_obj.stem)

        # 4.读取文档md_content，方便下一步处理图片
        with open(md_path,"r",encoding="utf-8") as md_file:
            md_content = md_file.read()
        # 5.设置state结果
        state["md_content"] = md_content
        state["md_path"] = md_path
        return state

    def _step_1_validate_paths(self, state:ImportGraphState):
        """
        检验参数和配置信息
        """

        pdf_path = state.get("pdf_path")
        if not pdf_path:
            raise StateFieldError(field_name="pdf_path",expected_type=str)
        file_dir = state.get("file_dir")
        if not file_dir:
            raise StateFieldError(field_name="file_dir", expected_type=str)

        # 2.path路径封装
        # Path对象提供了一系列开箱即用的属性，无需自己写正则或字符串切割去提取文件名：
        # .stem：获取不带后缀的文件名（如AolynkCB304n）
        # .name：获取带后缀的文件名（如olynkCB304n.pdf）
        # .suffix：获取后缀（如.pdf）
        # .parent：获取父目录
        pdf_path_obj = Path(pdf_path)
        output_dir_obj = Path(file_dir)


        # 3.文档是否存在
        if not pdf_path_obj.exists():
            raise FileProcessingError(message=f"输入文件不存在：{pdf_path}")
        if not output_dir_obj.exists():
            raise FileProcessingError(message=f"输出目录不存在：{output_dir_obj}")
        return pdf_path_obj,output_dir_obj

    def _step_2_upload_and_poll(self, pdf_path_obj):
        """
        上传并且获得下载链接
        """
        logging.info(f"_step_2_upload_and_poll上传到mineru服务器，并且获得下载地址")

        # 1.校验api_token和base_url
        api_token = mineru_config.api_token
        base_url = mineru_config.base_url
        if not api_token:
            raise FileProcessingError(message="api_token未配置")
        if not base_url:
            raise FileProcessingError(message="base_url未配置")

        # 2.申请上传来链接post
        header = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_token}"
        }
        data = {
            "files": [
                {"name": pdf_path_obj.name}
            ],
            "model_version": "vlm",
            "is_ocr": True
        }
        url = f"{base_url}/file-urls/batch"
        response = requests.post(url, headers=header, json=data)
        if response.status_code !=200:
            raise FileProcessingError(message=f"申请上传文件失败：{response.text}")
        result = response.json()
        if result.get("code") != 0:
            raise FileProcessingError(message=f"申请上传文件失败：{result.get('message')}")
        batch_id = result["data"]["batch_id"]
        signed_url = result["data"]["file_urls"][0]

        # 3.上传文件put
        with open(pdf_path_obj,"rb") as pdf_file:
            res_upload = requests.put(signed_url,data=pdf_file)
            if res_upload.status_code != 200:
                raise PdfConversionError(f"文件上传失败：状态码：{res_upload.status_code}，响应结果：{res_upload}")
            self.logger.info(f"文件上传成功！")

        # 4.获取下载链接get（循环+过期）
        poll_url = f"{base_url}/extract-results/batch/{batch_id}"  #检查转化结果
        start_time = time.time()  # 记录开始时间
        timeout_seconds = 600  # 最大超时时间
        poll_interval = 20  # 轮询间隔时间
        while True:
            if time.time() - start_time > timeout_seconds:
                raise PdfConversionError("【任务轮询】等待解析超时（超过10分钟）")

            try:
                # 核心：每次请求加上超时，并捕获网络异常
                res_poll = requests.get(url=poll_url, headers=header, timeout=15)  #获得下载链接
            except requests.exceptions.RequestException as e:
                logging.warning(f"【网络波动】请求异常：{e}，将在 {poll_interval} 秒后重试...")
                time.sleep(poll_interval)
                continue  # 网络异常就等3秒重来
            if res_poll.status_code != 200:
                raise PdfConversionError(f"【任务轮询】HTTP请求失败，状态码：{res_poll.status_code}，响应内容：{res_poll}")
            # 走到这行说明已经i请求成功了，但是不能证明转化任务成功了
            poll_data = res_poll.json()
            if poll_data.get("code") != 0:
                raise PdfConversionError(f"【任务轮询】业务错误，返回数据：{poll_data}")
            extract_results = poll_data["data"]["extract_result"]  #任务结果
            extract_result = extract_results[0]  #下载链接对象
            extract_state = extract_result["state"]  #下载状态
            print(f"转化结果：{extract_state}...")
            if extract_state == "done":
                full_zip_url = extract_result["full_zip_url"]
                return full_zip_url  #返回下载链接


    DOWNLOAD_MAX_RETRIES = 2  # 每种模式的最大尝试次数
    DOWNLOAD_CONNECT_TIMEOUT = 10  # 建连超时（秒）
    DOWNLOAD_READ_TIMEOUT = 120  # 读取超时（秒）
    DOWNLOAD_CHUNK_SIZE = 1024 * 1024  # 分块写入大小（1MB）

    def _download_once(self, session: requests.Session, url: str, save_path: Path):
        """单次下载，失败时抛异常"""
        # stream=True 分块下载，避免大文件一次性读入内存
        with session.get(
                url,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"},
                stream=True,
                timeout=(self.DOWNLOAD_CONNECT_TIMEOUT, self.DOWNLOAD_READ_TIMEOUT),
        ) as response:
            if response.status_code != 200:
                raise FileProcessingError(message=f"获得下载文件失败:{response.status_code}")
            with open(save_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=self.DOWNLOAD_CHUNK_SIZE):
                    if chunk:
                        f.write(chunk)
        # 校验下载的是有效 zip，防止拿到不完整/错误的响应体
        if not zipfile.is_zipfile(save_path):
            raise FileProcessingError(message="下载的文件不是有效的ZIP压缩包")

    def _download_file(self, url: str, save_path: Path):
        """
        下载文件，网络/SSL 波动时自动重试

        MinerU 的 CDN（cdn-mineru.openxlab.org.cn）在部分代理（如本机 Clash 7890）
        下转发 TLS 会被中途断开，报 SSLEOFError；而直连正常。因此先直连
        （trust_env=False 忽略系统代理），全部失败后再回退到系统代理，
        以兼容必须走代理的网络环境。
        """
        modes = [(False, "直连"), (True, "系统代理")]
        last_error = None
        total_attempts = self.DOWNLOAD_MAX_RETRIES * len(modes)
        attempt = 0
        for trust_env, mode in modes:
            session = requests.Session()
            session.trust_env = trust_env
            try:
                for retry in range(1, self.DOWNLOAD_MAX_RETRIES + 1):
                    attempt += 1
                    try:
                        self._download_once(session, url, save_path)
                        return
                    except (requests.exceptions.RequestException, OSError, FileProcessingError) as e:
                        last_error = e
                        if retry < self.DOWNLOAD_MAX_RETRIES:
                            wait = min(2 ** retry, 10)  # 指数退避
                            self.logger.warning(
                                f"【下载重试】{mode}第 {retry}/{self.DOWNLOAD_MAX_RETRIES} 次失败：{e}，{wait} 秒后重试..."
                            )
                            time.sleep(wait)
            finally:
                session.close()

        # 所有模式均失败，清理残留文件后再抛出异常
        save_path.unlink(missing_ok=True)
        raise FileProcessingError(
            message=f"下载解析结果失败（共尝试 {attempt}/{total_attempts} 次，含直连和系统代理）：{url}",
            cause=last_error,
        )

    def _step_3_download_and_extract(self, zip_url:str, output_dir_obj:Path,pdf_stem:str):

        logging.info(f"_step_3_download_and_extract下载并解压改名")

        # 1.下载
        zip_save_path = output_dir_obj / f"{pdf_stem}_result.zip"
        self._download_file(zip_url, zip_save_path)

        # 2.创建目录
        extract_target_dir = output_dir_obj / pdf_stem
        extract_target_dir.mkdir(parents=True, exist_ok=True)

        # 3.解压
        with zipfile.ZipFile(zip_save_path,"r") as zip_file_obj:
            zip_file_obj.extractall(extract_target_dir)
        self.logger.info(f"【ZIP解压】开始解压ZIP包：{extract_target_dir} ...")

        # 4.改名
        self.logger.info(f"【MD重命名】找到MinerU生成的full.md文件")
        target_md_file = extract_target_dir / "full.md"
        self.logger.info(f"【MD重命名】开始将full.md文件进行重命名")
        new_md_path = target_md_file.with_name(f"{pdf_stem}.md")
        # replace 而非 rename：Windows 上目标文件已存在时 rename 会报 WinError 183，
        # 重复导入同一份文档时直接覆盖旧的 .md
        target_md_file.replace(new_md_path)
        self.logger.info(f"【MD重命名】重命名成功，文件名：{pdf_stem}.md")
        return str(new_md_path.absolute()) #返回绝对路径



if  __name__ == "__main__":
    setup_logging()
    init_state = {
        "pdf_path":r"E:\AI Agent\g0525\doc\H3C LA2608室内无线网关 用户手册-6W100-整本手册.pdf",
        "file_dir":r"E:\AI Agent\g0525\output"
    }
    node = NodePDFToMD()
    # result = node.process(init_state)不用写.process是因为NodePDFToMD继承了base.py而在base.py中有process方法可以自动调用
    result = node(init_state)
    dumps = json.dumps(result,ensure_ascii=False,indent=4)
    print(dumps)