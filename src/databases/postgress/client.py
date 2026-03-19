import os
import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

# override=False: variáveis já definidas (ex.: docker-compose) não são sobrescritas por .env
load_dotenv(override=False)

class PostgresManager:
    def __init__(self):
        self._host = os.getenv("POSTGRES_HOST", "localhost")
        # docker-compose.yaml pode fornecer POSTGRES_DB (enquanto o código usa POSTGRES_DBNAME)
        self._dbname = os.getenv("POSTGRES_DBNAME", os.getenv("POSTGRES_DB", "postgres"))
        self._user = os.getenv("POSTGRES_USER", "postgres")
        self._password = os.getenv("POSTGRES_PASSWORD", "admin")
        self._port = int(os.getenv("POSTGRES_PORT", 5432))
        self.conn = None

    def connect(self):
        if self.conn is None:
            self.conn = psycopg2.connect(
                host=self._host,
                dbname=self._dbname,
                user=self._user,
                password=self._password,
                port=self._port,
            )

    def disconnect(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def test_connection(self) -> bool:
        try:
            self.connect()
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
            return True
        except Exception:
            return False

    def get_table_info(self, table_name: str):
        try:
            self.connect()
            cursor = self.conn.cursor(cursor_factory=psycopg2.extras.DictCursor)

            query_table = """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_name = %s
                  AND table_type = 'BASE TABLE'
                  AND table_schema NOT IN ('pg_catalog', 'information_schema');
            """
            cursor.execute(query_table, (table_name,))
            row = cursor.fetchone()
            if not row:
                return f"Tabela '{table_name}' não encontrada.", None

            schema, table = row["table_schema"], row["table_name"]

            query_columns = """
                SELECT column_name, data_type, is_nullable, column_default
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position;
            """
            cursor.execute(query_columns, (schema, table))
            columns = cursor.fetchall()
            if not columns:
                return f"Nenhuma coluna encontrada para a tabela '{table_name}'.", None

            column_details = []
            for col in columns:
                default_value = col["column_default"]
                default_info = f" DEFAULT {default_value}" if default_value else ""
                column_details.append(f"{col['column_name']} ({col['data_type']}){default_info}")

            full_name = f"{schema}.{table}"
            return full_name, column_details

        except Exception as e:
            print(f"Erro ao buscar informações da tabela: {e}")
            return f"Erro ao buscar informações da tabela: {e}", None
        finally:
            if 'cursor' in locals() and cursor:
                cursor.close()

    def _querying(self, query: str, force_use_db=True):
        try:
            self.connect()
            with self.conn.cursor() as cur:
                cur.execute(query)
                return cur.fetchall()
        except Exception as e:
            print(f"Erro ao executar consulta: {e}")
            return None

    def _execute_query(self, query: str):
        try:
            self.connect()
            with self.conn.cursor() as cur:
                cur.execute(query)
                self.conn.commit()
        except Exception as e:
            print(f"Erro ao executar comando: {e}")
            self.conn.rollback()
            raise