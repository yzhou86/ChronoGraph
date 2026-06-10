"""
配置文件
"""
import os
from dotenv import load_dotenv

load_dotenv()

# 千问API配置
QWEN_API_KEY = (os.getenv("QWEN_API_KEY") or os.getenv("DASHSCOPE_API_KEY") or "").strip()
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen-plus")
# 可选: 非北京地域时可配置 DashScope SDK base_http_api_url
# 例如: https://dashscope-intl.aliyuncs.com/api/v1
DASHSCOPE_BASE_HTTP_API_URL = os.getenv("DASHSCOPE_BASE_HTTP_API_URL", "").strip().rstrip("/")

# Neo4j配置
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "12345678")

# Neo4j安装路径（自动探测）
NEO4J_POSSIBLE_PATHS = [
    os.path.expanduser("~/AppData/Local/Neo4j Relate/Neo4jDesktop/relate-data/dbmss/dbms-*/"),
    "C:/Program Files/Neo4j Desktop/",
    os.path.expanduser("~/.Neo4jDesktop/"),
    "D:/Neo4j/",
    "C:/neo4j/",
]

# 数据路径
DATA_DIR = "data/东周列国志"

# 图数据输出目录
GRAPH_OUTPUT_DIR = "data/graph"
