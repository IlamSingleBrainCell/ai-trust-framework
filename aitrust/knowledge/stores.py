"""Stores return (chunk ordinal, similarity). Text stays in the local snapshot."""
import json
import os
from contextlib import closing
import sqlite3


class SQLite:
    def __init__(self, directory, namespace, dimensions):
        self.path = directory / (namespace + ".sqlite")

    def put(self, vectors):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors(id INTEGER PRIMARY KEY, data TEXT)")
            db.execute("DELETE FROM vectors")
            db.executemany("INSERT INTO vectors VALUES(?,?)",
                           ((i, json.dumps(v)) for i, v in enumerate(vectors)))

    def search(self, query, limit):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = [(i, sum(x*y for x, y in zip(json.loads(data), query, strict=True)))
                    for i, data in db.execute("SELECT id,data FROM vectors")]
        return sorted(rows, key=lambda r: -r[1])[:limit]


class PgVector:
    def __init__(self, directory, namespace, dimensions):
        self.namespace = namespace

    def connect(self):
        import psycopg
        return psycopg.connect(os.environ["AITRUST_POSTGRES_DSN"], connect_timeout=5)

    def put(self, vectors):
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS aitrust_vectors (
                       scope text, id integer, embedding vector, PRIMARY KEY(scope,id))""")
            db.execute("DELETE FROM aitrust_vectors WHERE scope=%s", (self.namespace,))
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO aitrust_vectors VALUES (%s,%s,%s::vector)",
                                   [(self.namespace, i, json.dumps(v)) for i, v in enumerate(vectors)])

    def search(self, query, limit):
        with self.connect() as db:
            return db.execute("""SELECT id, 1 - (embedding <=> %s::vector) AS score
                               FROM aitrust_vectors WHERE scope=%s ORDER BY score DESC,id LIMIT %s""",
                              (json.dumps(query), self.namespace, limit)).fetchall()


class Qdrant:
    def __init__(self, directory, namespace, dimensions):
        self.path = str(directory / "qdrant")
        self.name, self.dim = namespace, dimensions

    def client(self):
        from qdrant_client import QdrantClient
        return QdrantClient(path=self.path)

    def put(self, vectors):
        from qdrant_client import models
        with closing(self.client()) as client:
            if not client.collection_exists(self.name):
                client.create_collection(self.name, vectors_config=models.VectorParams(
                    size=self.dim, distance=models.Distance.COSINE))
            client.upsert(self.name, points=[models.PointStruct(id=i, vector=v)
                                             for i, v in enumerate(vectors)], wait=True)

    def search(self, query, limit):
        with closing(self.client()) as client:
            return [(int(p.id), p.score) for p in
                    client.query_points(self.name, query=query, limit=limit).points]


class Chroma:
    def __init__(self, directory, namespace, dimensions):
        import chromadb
        self.client = chromadb.PersistentClient(path=str(directory / "chroma"))
        self.name = namespace

    def put(self, vectors):
        collection = self.client.get_or_create_collection(
            self.name, embedding_function=None, metadata={"hnsw:space": "cosine"})
        for start in range(0, len(vectors), 256):
            batch = vectors[start:start+256]
            collection.upsert(ids=[str(start+i) for i in range(len(batch))], embeddings=batch)

    def search(self, query, limit):
        collection = self.client.get_collection(self.name, embedding_function=None)
        result = collection.query(query_embeddings=[query], n_results=limit, include=["distances"])
        return [(int(i), 1 - d) for i, d in zip(result["ids"][0], result["distances"][0], strict=True)]


STORES = {"sqlite": SQLite, "pgvector": PgVector, "qdrant": Qdrant, "chroma": Chroma}
