"""
Neo4j管理模块 - 自动启动和管理Neo4j数据库
"""
import subprocess
import time
import os
import signal
import platform
from config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD, NEO4J_POSSIBLE_PATHS

class Neo4jManager:
    def __init__(self):
        self.neo4j_process = None
        self.neo4j_home = None
        self.is_external = False  # 是否是外部已启动的Neo4j

    def find_neo4j_installation(self):
        """查找Neo4j安装路径"""
        # 检查环境变量
        neo4j_home = os.environ.get('NEO4J_HOME')
        if neo4j_home and os.path.exists(neo4j_home):
            return neo4j_home

        # 检查常见路径
        for pattern in NEO4J_POSSIBLE_PATHS:
            if '*' in pattern:
                import glob
                matches = glob.glob(pattern)
                if matches:
                    return matches[0]
            elif os.path.exists(pattern):
                return pattern

        return None

    def check_neo4j_running(self):
        """检查Neo4j是否已经在运行"""
        try:
            from neo4j import GraphDatabase
            driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
            with driver.session() as session:
                session.run("RETURN 1")
            driver.close()
            return True
        except:
            return False

    def start_neo4j_docker(self):
        """使用Docker启动Neo4j"""
        try:
            # 检查Docker是否可用
            result = subprocess.run(['docker', '--version'], capture_output=True, text=True)
            if result.returncode != 0:
                return False, "Docker未安装或未启动"

            # 检查是否已有Neo4j容器
            result = subprocess.run(
                ['docker', 'ps', '-a', '--filter', 'name=neo4j', '--format', '{{.Names}}'],
                capture_output=True, text=True
            )

            if 'neo4j' in result.stdout:
                # 启动已有容器
                subprocess.run(['docker', 'start', 'neo4j'], capture_output=True)
                print("[Neo4j] 启动已有容器...")
            else:
                # 创建新容器
                subprocess.run([
                    'docker', 'run', '-d',
                    '--name', 'neo4j',
                    '-p', '7474:7474',
                    '-p', '7687:7687',
                    '-e', f'NEO4J_AUTH={NEO4J_USER}/{NEO4J_PASSWORD}',
                    'neo4j:latest'
                ], capture_output=True)
                print("[Neo4j] 创建新容器...")

            # 等待启动
            for i in range(30):
                time.sleep(1)
                if self.check_neo4j_running():
                    return True, "Docker Neo4j启动成功"

            return False, "Docker Neo4j启动超时"

        except FileNotFoundError:
            return False, "Docker未安装"
        except Exception as e:
            return False, f"Docker启动失败: {e}"

    def start_neo4j_windows(self):
        """在Windows上启动Neo4j"""
        neo4j_home = self.find_neo4j_installation()

        if neo4j_home:
            # 尝试使用neo4j命令
            console_path = os.path.join(neo4j_home, 'bin', 'neo4j-console.bat')
            if os.path.exists(console_path):
                try:
                    subprocess.Popen(
                        [console_path, 'start'],
                        cwd=os.path.join(neo4j_home, 'bin'),
                        creationflags=subprocess.CREATE_NEW_CONSOLE
                    )
                    return True, f"从 {neo4j_home} 启动Neo4j"
                except Exception as e:
                    return False, f"启动失败: {e}"

        return False, "未找到Neo4j安装"

    def wait_for_neo4j(self, timeout=60):
        """等待Neo4j启动完成"""
        print("[Neo4j] 等待服务启动...")
        start_time = time.time()

        while time.time() - start_time < timeout:
            if self.check_neo4j_running():
                return True
            time.sleep(2)

        return False

    def start(self):
        """启动Neo4j"""
        print("=" * 50)
        print("[Neo4j] 正在检查服务状态...")
        print("=" * 50)

        # 先检查是否已运行
        if self.check_neo4j_running():
            print("[Neo4j] 服务已在运行中 (外部)")
            self.is_external = True
            return True

        print("[Neo4j] 服务未运行，尝试启动...")

        # 尝试Docker方式
        success, msg = self.start_neo4j_docker()
        if success:
            print(f"[Neo4j] {msg}")
            if self.wait_for_neo4j():
                print("[Neo4j] 服务启动成功!")
                return True
            else:
                print("[Neo4j] Docker启动超时")

        # 尝试本地安装
        if platform.system() == 'Windows':
            success, msg = self.start_neo4j_windows()
            if success:
                print(f"[Neo4j] {msg}")
                if self.wait_for_neo4j():
                    return True

        print("[Neo4j] 自动启动失败，请手动启动Neo4j:")
        print("  方式1: docker run -d -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/12345678 neo4j")
        print("  方式2: 启动Neo4j Desktop并运行数据库")
        print("=" * 50)

        return False

    def stop(self):
        """停止Neo4j（仅停止我们启动的）"""
        if self.is_external:
            return

        try:
            subprocess.run(['docker', 'stop', 'neo4j'], capture_output=True)
            print("[Neo4j] 服务已停止")
        except:
            pass


# 全局管理器
neo4j_manager = Neo4jManager()


def ensure_neo4j_running():
    """确保Neo4j正在运行"""
    return neo4j_manager.start()


if __name__ == "__main__":
    # 测试
    if ensure_neo4j_running():
        print("\nNeo4j连接测试成功!")
        from db_client import Neo4jClient
        client = Neo4jClient()
        if client.connect():
            print(f"实体数: {client.get_entity_count()}")
            print(f"关系数: {client.get_relation_count()}")
            client.close()