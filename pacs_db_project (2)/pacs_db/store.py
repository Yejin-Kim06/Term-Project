"""저장소 계층. 같은 인터페이스로 Firestore(실제)와 메모리(테스트)를 바꿔 씁니다.

Firestore는 여러 필드를 정렬·범위 조건과 함께 쓰면 복합 인덱스가 필요하므로,
저장소는 '같은 값(==) 조건'만 처리하고 정렬·범위 필터는 서비스에서 파이썬으로 합니다.
"""
import copy


class Store:
    def get(self, path): raise NotImplementedError
    def create(self, path, data): raise NotImplementedError   # 이미 있으면 False
    def set(self, path, data): raise NotImplementedError
    def update(self, path, data): raise NotImplementedError
    def delete(self, path): raise NotImplementedError
    def add(self, collection, data): raise NotImplementedError  # 자동 ID 반환
    def query(self, collection, equals=None): raise NotImplementedError  # [{'id':..., ...}]


class MemoryStore(Store):
    def __init__(self):
        self.docs = {}
        self._counter = 0

    def get(self, path):
        doc = self.docs.get(path)
        return copy.deepcopy(doc) if doc is not None else None

    def create(self, path, data):
        if path in self.docs:
            return False
        self.docs[path] = copy.deepcopy(data)
        return True

    def set(self, path, data):
        self.docs[path] = copy.deepcopy(data)

    def update(self, path, data):
        if path not in self.docs:
            raise KeyError(path)
        self.docs[path].update(copy.deepcopy(data))

    def delete(self, path):
        self.docs.pop(path, None)

    def add(self, collection, data):
        self._counter += 1
        doc_id = f"auto{self._counter:06d}"
        self.docs[f"{collection}/{doc_id}"] = copy.deepcopy(data)
        return doc_id

    def query(self, collection, equals=None):
        prefix = collection + "/"
        found = []
        for path, data in self.docs.items():
            if not path.startswith(prefix) or "/" in path[len(prefix):]:
                continue
            if all(data.get(key) == value for key, value in (equals or {}).items()):
                found.append({**copy.deepcopy(data), "id": path[len(prefix):]})
        return found


class FirestoreStore(Store):
    def __init__(self, client):
        self.db = client

    def get(self, path):
        snap = self.db.document(path).get()
        return snap.to_dict() if snap.exists else None

    def create(self, path, data):
        from google.api_core.exceptions import AlreadyExists
        try:
            self.db.document(path).create(data)
            return True
        except AlreadyExists:
            return False

    def set(self, path, data):
        self.db.document(path).set(data)

    def update(self, path, data):
        self.db.document(path).update(data)

    def delete(self, path):
        self.db.document(path).delete()

    def add(self, collection, data):
        _, ref = self.db.collection(collection).add(data)
        return ref.id

    def query(self, collection, equals=None):
        from google.cloud.firestore_v1.base_query import FieldFilter
        query = self.db.collection(collection)
        for key, value in (equals or {}).items():
            query = query.where(filter=FieldFilter(key, "==", value))
        return [{**doc.to_dict(), "id": doc.id} for doc in query.stream()]
