import unittest

from mkg.bm25 import BM25Index


class BM25Test(unittest.TestCase):
    def test_exact_term_ranks_first(self):
        index = BM25Index()
        index.add("a", "连接被拒绝，错误码 ERR_CONN_REFUSED，请检查防火墙")
        index.add("b", "语义检索使用向量 embedding 寻找相近段落")
        results = index.search("ERR_CONN_REFUSED", k=2)
        self.assertEqual(results[0][0], "a")

    def test_chinese_query(self):
        index = BM25Index()
        index.add("a", "混合检索使用 BM25 抓精确关键词命中")
        index.add("b", "部署流程与回滚预案")
        results = index.search("关键词命中", k=2)
        self.assertEqual(results[0][0], "a")

    def test_empty(self):
        self.assertEqual(BM25Index().search("x"), [])


if __name__ == "__main__":
    unittest.main()