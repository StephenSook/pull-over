/** Ports for the browser checks: the built site (vite preview) and the stand-in bridge. */
export const SITE_PORT = 4173;
// Not 8090 or 8091: QNX guests forward those to their bridge on this Mac (tools/qemu/run-po.sh).
export const MOCK_PORT = 48091;
export const MOCK = `http://127.0.0.1:${MOCK_PORT}`;
