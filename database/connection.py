import mysql.connector
from mysql.connector import Error


class DatabaseConnection:
    def __init__(self, config):
        self.config = config

    def connect(self):
        return mysql.connector.connect(
            host=self.config["MYSQL_HOST"],
            port=self.config["MYSQL_PORT"],
            database=self.config["MYSQL_DATABASE"],
            user=self.config["MYSQL_USER"],
            password=self.config["MYSQL_PASSWORD"],
            autocommit=False,
            charset="utf8mb4",
            collation="utf8mb4_unicode_ci",
        )

    def health_check(self):
        connection = None
        try:
            connection = self.connect()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            return True
        except Error:
            return False
        finally:
            if connection is not None and connection.is_connected():
                connection.close()
