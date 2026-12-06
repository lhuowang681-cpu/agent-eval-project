/** Acceptance tests use injected generators and local DB/Python boundaries. */
globalThis.fetch = async () => {
  throw new Error('Unmocked HTTP is disabled in diagnosis acceptance tests');
};
