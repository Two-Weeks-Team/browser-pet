# 0002 Store personal memory in one encrypted database

The core stores captured content, its FTS5 keyword index and 256-dimensional embeddings in the same SQLCipher database. The Mac app supplies the key from Keychain. A page update replaces its derived index data when the title or text changes. Deleting a page removes the page and its search entries in the same transaction.

The core reads the vectors as needed and scores them by exact cosine similarity using bounded batches. Page IDs break ties. It can produce the same search order after restarting because the vectors are stored with the source records.

M0 measured 5.3 ms for a Qdrant Edge search over 200,000 synthetic vectors of 256 dimensions. A separate in-memory NumPy experiment on 200,000 synthetic vectors of the same size measured 5.67 ms median and 6.84 ms p95 for 40 searches, with 450.9 MiB peak RSS. These were measurements of similarity search. M2a also exercises the encrypted database, encoder and browser; the [roadmap](../ROADMAP.md#m2a-memory-capture-and-search--020) records the acceptance checks.
