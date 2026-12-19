import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import memory_store


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.patch = patch.object(memory_store, "DB_PATH", self.path)
        self.patch.start()
        memory_store.initialize()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_memories_require_consent_and_persist(self):
        user = "a" * 36
        memory_store.add_memory(user, "preference", "Prefers concise answers")
        self.assertEqual(memory_store.relevant_memories(user), [])
        memory_store.set_preferences(user, memory_consent=True, memory_enabled=True)
        memory_store.add_memory(user, "preference", "Prefers concise answers")
        memory_store.initialize()
        self.assertEqual(memory_store.relevant_memories(user), [
            {"category": "preference", "content": "Prefers concise answers"}
        ])
        rows = memory_store.list_memories(user)
        self.assertEqual(len(rows), 1)
        self.assertEqual(memory_store.update_memory(user, rows[0]["id"], "preference", "Likes concise answers", 4), 1)
        self.assertEqual(memory_store.delete_memory(user, rows[0]["id"]), 1)
        self.assertEqual(memory_store.list_memories(user), [])

    def test_history_is_opt_in_and_scoped(self):
        user, other = "b" * 36, "c" * 36
        conversation = memory_store.create_conversation(user)
        memory_store.save_message(user, conversation["id"], "user", "Not stored yet")
        self.assertEqual(memory_store.get_conversation(user, conversation["id"])["messages"], [])
        self.assertEqual(memory_store.recent_conversation_context(user), [])
        memory_store.set_preferences(user, history_enabled=True)
        memory_store.save_message(user, conversation["id"], "user", "Saved text")
        self.assertEqual(len(memory_store.get_conversation(user, conversation["id"])["messages"]), 1)
        self.assertEqual(memory_store.recent_conversation_context(user), [{"role": "user", "content": "Saved text"}])
        self.assertIsNone(memory_store.get_conversation(other, conversation["id"]))
        self.assertEqual(memory_store.delete_conversation(user, conversation["id"]), 1)
        self.assertIsNone(memory_store.get_conversation(user, conversation["id"]))


if __name__ == "__main__":
    unittest.main()
