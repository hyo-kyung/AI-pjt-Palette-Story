"""Offline regression tests: real chunker/documents, fake stores and external APIs."""
import importlib
import json
import logging
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock

SRC = Path(__file__).resolve().parents[1] / 'UI' / 'src'
sys.path.insert(0, str(SRC))
config = types.ModuleType('config')
config.WIKI_CHUNK_SIZE = 80
config.WIKI_CHUNK_OVERLAP = 10
config.ARTWORK_WIKI_COLLECTION = 'artwork_wiki'
config.ARTWORK_MAX_PAGES = 1
config.SEARCH_LIMIT = 5
sys.modules['config'] = config
sys.modules['artworks'] = types.SimpleNamespace(to_text=lambda a: a['title'])
sys.modules['llm'] = types.SimpleNamespace(KEYWORD_MODEL='test', SELECT_MODEL='test',
    get_llm=Mock(side_effect=AssertionError('No LLM API calls allowed in these tests')))
wiki = types.SimpleNamespace(search=Mock(), fetch_page=Mock())
sys.modules['wiki_api'] = wiki

class Store:
    def __init__(self): self.docs = {}; self.added = 0
    def get(self, where=None, **kw):
        values = [(key,doc) for key,doc in self.docs.items()
                  if not where or doc.metadata.get('artwork_id') == where['artwork_id']]
        return {'ids':[key for key,_ in values], 'metadatas':[doc.metadata for _,doc in values]}
    def add_documents(self, docs, ids):
        for key,doc in zip(ids,docs): self.docs[key] = doc; self.added += 1
    def delete(self, ids):
        for key in ids: self.docs.pop(key,None)

vectors = types.SimpleNamespace(get_store=Mock(),existing_ids=lambda store, ids:set(ids)&set(store.docs))
sys.modules['vector_store'] = vectors
import reindex_artwork_wiki as reindex
import collect_artwork_wiki as collect
import ui_errors

class RequirementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        config.ARTWORK_WIKI_DIR = Path(self.temp.name)
        config.ARTWORK_WIKI_MANIFEST = Path(self.temp.name)/'manifest.txt'
        config.WIKI_CHUNK_SIZE, config.WIKI_CHUNK_OVERLAP = 80,10
        config.ARTWORK_MAX_PAGES = 1
        self.store = Store()
        vectors.get_store = Mock(return_value=self.store)
        self.art = {'artwork_id':'test','title':'The Starry Night','artist':'Vincent van Gogh'}
        self.page = {'artwork_id':'test','page_id':'core','title':'별이 빛나는 밤',
                     'text':'반 고흐가 그린 회화이다.', 'url':'https://example.test/core'}
        self.candidate = {'page_id':'core','title':'별이 빛나는 밤','snippet':'반 고흐의 회화'}
        collect.core_aliases = lambda art:[art['title'],'별이 빛나는 밤']
        collect.time.sleep = lambda _:None
        collect.extract_keywords = Mock(return_value=[])
        collect.select_documents = Mock(return_value=[])
        wiki.search = Mock(return_value=[self.candidate])
        wiki.fetch_page = Mock(return_value=self.page)

    def cache(self, page, name='page.json'):
        (config.ARTWORK_WIKI_DIR/name).write_text(json.dumps(page),encoding='utf-8')

    def test_short_core_is_indexed_without_llm_selection(self):
        result = collect.collect_for_artwork(self.art)
        self.assertIn('core',result['core_page_ids'])
        self.assertTrue(self.store.docs)
        collect.select_documents.assert_not_called()
        self.assertTrue(all(doc.metadata['is_core_artwork'] for doc in self.store.docs.values()))

    def test_core_bypasses_full_general_document_cap(self):
        self.cache({**self.page,'page_id':'background','title':'미술사','text':'배경 설명 '*50})
        result = collect.collect_for_artwork(self.art)
        self.assertEqual(set(result['page_ids']),{'background','core'})
        collect.extract_keywords.assert_not_called()
        collect.select_documents.assert_not_called()

    def test_repeated_question_does_not_search_or_duplicate(self):
        collect.collect_for_artwork(self.art)
        added, searches, downloads = self.store.added, wiki.search.call_count, wiki.fetch_page.call_count
        collect.collect_for_artwork(self.art)
        self.assertEqual((self.store.added,wiki.search.call_count,wiki.fetch_page.call_count),(added,searches,downloads))

    def test_repeated_question_below_page_cap_skips_keyword_generation(self):
        config.ARTWORK_MAX_PAGES = 5
        collect.extract_keywords = Mock(side_effect=[[], ['new random keyword']])
        first = collect.collect_for_artwork(self.art, '같은 질문')
        self.assertEqual(len(first['page_ids']), 1)
        counts = (wiki.search.call_count, wiki.fetch_page.call_count, self.store.added)
        second = collect.collect_for_artwork(self.art, '같은 질문')
        self.assertEqual(collect.extract_keywords.call_count, 1)
        self.assertEqual(counts, (wiki.search.call_count, wiki.fetch_page.call_count, self.store.added))
        self.assertEqual(first['completed_questions'], second['completed_questions'])

    def test_different_question_below_page_cap_can_collect(self):
        config.ARTWORK_MAX_PAGES = 5
        collect.collect_for_artwork(self.art, '첫 번째 질문')
        collect.collect_for_artwork(self.art, '다른 질문')
        self.assertEqual(collect.extract_keywords.call_count, 2)
        record = collect.load_manifest()['test']
        self.assertEqual(len(record['completed_questions']), 2)

    def test_core_failure_can_be_retried(self):
        wiki.fetch_page = Mock(side_effect=[RuntimeError('download failure'),self.page])
        with self.assertLogs('collect_artwork_wiki',level='ERROR'):
            first = collect.collect_for_artwork(self.art)
        self.assertNotIn('The Starry Night',first['core_keywords'])
        second = collect.collect_for_artwork(self.art)
        self.assertIn('core',second['core_page_ids'])

    def test_disambiguation_and_unrelated_pages_are_not_forced(self):
        self.assertFalse(collect.is_core_document(self.art,{'title':'별이 빛나는 밤 (동음이의)','snippet':'그림'}))
        self.assertFalse(collect.is_core_document(self.art,{'title':'고흐','snippet':'별이 빛나는 밤을 그린 화가'}))
        self.assertFalse(collect.is_core_document(self.art,{'title':'별이 빛나는 밤','snippet':'라디오 프로그램'}))

    def test_restore_all_and_idempotence(self):
        self.cache(self.page)
        self.cache({**self.page,'artwork_id':'other','page_id':'other'},'other.json')
        result = reindex.reindex_cached_documents(store=self.store)
        self.assertEqual(result['pages'],2)
        self.assertEqual({doc.metadata['artwork_id'] for doc in self.store.docs.values()},{'test','other'})
        self.assertEqual(reindex.reindex_cached_documents(store=self.store)['added'],0)

    def test_missing_index_restored_even_with_old_manifest_cap(self):
        self.cache({**self.page,'is_core_artwork':True})
        config.ARTWORK_WIKI_MANIFEST.write_text(json.dumps({'test':{'keywords':['old'],
            'page_ids':['core'],'titles':['별이 빛나는 밤'],'chunks':1}}),encoding='utf-8')
        collect.collect_for_artwork(self.art)
        self.assertTrue(self.store.docs)
        wiki.search.assert_not_called()

    def test_replace_removes_obsolete_chunks(self):
        from langchain_core.documents import Document
        self.cache({**self.page,'text':'긴 설명 문장입니다. '*50})
        self.store.docs['test:core:999']=Document(page_content='stale',metadata={'artwork_id':'test'})
        result = reindex.reindex_cached_documents('test',self.store,replace=True)
        self.assertEqual(result['deleted'],1)
        self.assertNotIn('test:core:999',self.store.docs)
        self.assertGreater(result['chunks'],1)

    def test_dry_run_has_no_store_or_embedding_calls(self):
        self.cache(self.page)
        result = reindex.reindex_cached_documents(dry_run=True)
        self.assertEqual(result['pages'],1)
        vectors.get_store.assert_not_called()

    def test_invalid_cache_does_not_delete_index(self):
        self.cache({'title':'incomplete'})
        self.store.delete=Mock()
        with self.assertRaises(ValueError):reindex.reindex_cached_documents(store=self.store,replace=True)
        self.store.delete.assert_not_called()

    def test_public_messages_do_not_contain_exception_details(self):
        error = RuntimeError('secret-token C:/private/file.py full prompt traceback')
        for operation in ui_errors.MESSAGES:
            message = ui_errors.public_message(operation,error)
            self.assertNotIn('secret-token',message)
            self.assertNotIn('private',message)
            self.assertNotIn('prompt',message)
        self.assertIn('API 키가 설정되지 않았습니다',ui_errors.public_message('index',RuntimeError('GMS_KEY가 없습니다. src/.env를 확인하세요.')))

if __name__ == '__main__':
    unittest.main(verbosity=2)
