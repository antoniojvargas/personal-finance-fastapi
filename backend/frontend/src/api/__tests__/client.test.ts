import { describe, it, expect } from 'vitest';
import { isApiError, getErrorMessage, isStatusError, ErrorCodes } from '../client';

describe('api client helpers', () => {
  describe('isApiError', () => {
    it('should identify ApiError', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isApiError(error)).toBe(true);
    });

    it('should reject plain Error', () => {
      expect(isApiError(new Error('test'))).toBe(false);
    });

    it('should reject null', () => {
      expect(isApiError(null)).toBe(false);
    });

    it('should reject string', () => {
      expect(isApiError('string')).toBe(false);
    });

    it('should reject object without status', () => {
      expect(isApiError({ code: 'ERROR' })).toBe(false);
    });
  });

  describe('getErrorMessage', () => {
    it('should extract first detail issue', () => {
      const error = {
        status: 422,
        code: 'VALIDATION_ERROR',
        message: 'Validation error',
        details: [{ field: 'email', issue: 'Invalid email' }],
      };
      expect(getErrorMessage(error)).toBe('Invalid email');
    });

    it('should fallback to message when no details', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(getErrorMessage(error)).toBe('Unauthorized');
    });

    it('should fallback to message when details empty', () => {
      const error = { status: 500, code: 'INTERNAL_ERROR', message: 'Server error', details: [] };
      expect(getErrorMessage(error)).toBe('Server error');
    });
  });

  describe('isStatusError', () => {
    it('should return true for matching status', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isStatusError(error, 401)).toBe(true);
    });

    it('should return false for non-matching status', () => {
      const error = { status: 401, code: 'UNAUTHORIZED', message: 'Unauthorized', details: [] };
      expect(isStatusError(error, 404)).toBe(false);
    });

    it('should return false for non-ApiError', () => {
      expect(isStatusError({ status: 401 }, 401)).toBe(false);
    });
  });

  describe('ErrorCodes', () => {
    it('should have all expected codes', () => {
      expect(ErrorCodes.UNAUTHORIZED).toBe('UNAUTHORIZED');
      expect(ErrorCodes.FORBIDDEN).toBe('FORBIDDEN');
      expect(ErrorCodes.NOT_FOUND).toBe('NOT_FOUND');
      expect(ErrorCodes.VALIDATION_ERROR).toBe('VALIDATION_ERROR');
      expect(ErrorCodes.RATE_LIMITED).toBe('RATE_LIMITED');
      expect(ErrorCodes.INTERNAL_ERROR).toBe('INTERNAL_ERROR');
      expect(ErrorCodes.CONFLICT).toBe('CONFLICT');
    });
  });
});
