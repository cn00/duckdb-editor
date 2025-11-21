import argparse
import re
import sys,io
import urllib.parse
from typing import Any

from umsgpack import pack, packb, unpackb


def find_widget_regexp(text: str, pattern: str, whole_word: int, case_sensitive: int):
    try:
        return 0 if re.search(pattern, "\\b(?:{pattern})\\b" if whole_word else text, 0 if case_sensitive else re.RegexFlag.I) is None else 1
    except re.error:  # Invalid regular expressions
        return 0

class Server:
    def __init__(self, database_filepath: str):
        if database_filepath.endswith(".duckdb"):
            import duckdb
            self.readwrite_connection = duckdb.connect(database_filepath)
            self.readonly_connection  = self.readwrite_connection # duckdb.connect(database_filepath, read_only=True)
            
            # self.readonly_connection.create_function("find_widget_regexp", find_widget_regexp, )
            # self.readwrite_connection.create_function("find_widget_regexp", find_widget_regexp)
        else:
            import sqlite3
            self.readonly_connection = sqlite3.connect("file:" + urllib.parse.quote(database_filepath) + "?mode=ro", uri=True)
            self.readwrite_connection = sqlite3.connect(database_filepath)

            if sys.version_info >= (3, 8, 3):  # `deterministic` is added in Python 3.8.3  https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.create_function
                self.readonly_connection.create_function("find_widget_regexp",  4, find_widget_regexp, deterministic=True)
                self.readwrite_connection.create_function("find_widget_regexp", 4, find_widget_regexp, deterministic=True)
            else:
                self.readonly_connection.create_function("find_widget_regexp", 4, find_widget_regexp)
                self.readwrite_connection.create_function("find_widget_regexp", 4, find_widget_regexp)

    def handle(self, request_bodyb, response_body_filepath: str):
        def return_(status: int, value: Any):
            print(f"Returning status:{status} response: {value}")
            if status == 200:
                with open(response_body_filepath, "wb") as f:
                    pack(value, f)
            else:
                with open(response_body_filepath, "w") as f:
                    f.write(str(value))
            return status

        # try:
            # request_body: { query: string, params: (null | number | bigint | string | Uint8Array | Buffer)[], mode: "w+" | "r" }
            # with open(request_body_filepath, "rb") as f:
        request_body = unpackb(request_bodyb)
        print(f"Received request: {request_body}")

        # try:
        if request_body["mode"] == "w+":
            # read-write
            with self.readwrite_connection as con:
                con.execute(request_body["query"], request_body["params"])
                return return_(200, None)
        else:
            # read-only
            with self.readonly_connection as con:
                cursor = con.execute(request_body["query"], request_body["params"])
            # if cursor is not None:
                # columns = cursor.description
                columns = [desc[0] for desc in cursor.description]
                # return return_(201, {"columns": cursor.description, "records": [{k: v for k, v in zip(columns, record)} for record in cursor.fetchall()]})
                return return_(201, {"columns": columns, "records": [{k:str(v) for k,v in zip(columns, row)} for row in cursor.fetchall()]})
            # else:
            #     return return_(202, None)
        # except Exception as err:
        #     return return_(400, f"{err}\nQuery: {request_body['query']}\nParams: {request_body['params']}")
        # except Exception as err:
        #     return return_(401, str(err))

    def close(self):
        self.readonly_connection.close()

        # Create a noop checkpoint to delete WAL files. https://www.sqlite.org/wal.html#avoiding_excessively_large_wal_files
        with self.readwrite_connection as con:
            con.execute("SELECT * FROM sqlite_master LIMIT 1").fetchall()
        self.readwrite_connection.close()
        print("Server closed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-filepath", type=str, required=True)
    parser.add_argument("--request-body-filepath", type=str, required=True)
    parser.add_argument("--response-body-filepath", type=str, required=True)
    args = parser.parse_args()
    print(f"Starting server with database: {args.database_filepath}")
    server = Server(args.database_filepath)
    try:
        while True:
            command = input().strip()
            print(f"Received command: {command}", flush=True)
            if command == "handle":
                server.handle(
                    packb({
                        'query': 'SELECT extension_name as name, loaded, installed, extension_version as version FROM duckdb_extensions() WHERE installed = ?', 
                        'params': ['true'],
                        'mode': 'r'
                    }), 
                    args.response_body_filepath
                )
            elif command == "close":
                # server.close()
                print("closed", flush=True)
            else:
                server.handle(
                    packb({
                        'query': command, 
                        'params': [],
                        'mode': 'r'
                    }),
                    args.response_body_filepath
                )
        #end while
    finally:
        server.close()
