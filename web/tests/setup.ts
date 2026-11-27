import '@testing-library/jest-dom/vitest';
import {afterEach} from 'vitest';
import {cleanup} from '@testing-library/react';
import {Request, Response, Headers} from 'cross-fetch';
// React Router uses Request during navigation. Keep its test implementation
// compatible with jsdom's AbortSignal rather than mixing browser and Node brands.
Object.assign(globalThis, {Request, Response, Headers});
afterEach(cleanup);
