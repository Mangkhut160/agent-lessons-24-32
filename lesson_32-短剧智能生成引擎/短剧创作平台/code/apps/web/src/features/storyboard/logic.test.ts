import { describe, expect, it } from 'vitest';

import { JobState } from '@/shared/contracts';

import { INLINE_SAVE_DEBOUNCE_MS } from './inline';
import {
  analyzeTimeline,
  deriveScriptStatuses,
  filterScripts,
  parseDroppedAsset,
  referenceWarnings,
  scriptLabel,
  subshotLabel,
} from './logic';
import {
  makeCharacter,
  makeJob,
  makeScript,
  makeSubshot,
} from './testFixtures';

describe('分镜工作台纯逻辑', () => {
  it('时间轴断档、重叠、越界与时长偏差分别定位到子分镜', () => {
    const subshots = [
      makeSubshot({ id: 's1', number: 1, start: 0, end: 4, duration: 4 }),
      makeSubshot({ id: 's2', number: 2, start: 5, end: 9, duration: 5 }),
      makeSubshot({ id: 's3', number: 3, start: 8, end: 12, duration: 4 }),
    ];

    const issues = analyzeTimeline(subshots, 10);

    expect(issues).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          code: 'GAP',
          subshotId: 's2',
          start: 4,
          end: 5,
        }),
        expect.objectContaining({
          code: 'DURATION_MISMATCH',
          subshotId: 's2',
        }),
        expect.objectContaining({
          code: 'OVERLAP',
          subshotId: 's3',
          start: 8,
          end: 9,
        }),
        expect.objectContaining({
          code: 'OUT_OF_BOUNDS',
          subshotId: 's3',
        }),
      ]),
    );
  });

  it('流程、任务、结果三组状态独立派生，不互相覆盖', () => {
    const script = makeScript({
      subshotCount: 2,
      currentVideoVersionId: 'av-video-old',
      locked: false,
    });
    const runningJob = makeJob({
      state: JobState.running,
      progress: 45,
      jobType: 'video.generate',
    });

    const rerunning = deriveScriptStatuses(script, [runningJob]);
    expect(rerunning.process.label).toBe('已拆分');
    expect(rerunning.task.label).toContain('生成中 45%');
    expect(rerunning.result.label).toBe('已出视频');

    const locked = deriveScriptStatuses(
      makeScript({ locked: true, currentVideoVersionId: null }),
      [
        makeJob({
          state: JobState.failed,
          errorMessage: '参考图失效',
        }),
      ],
    );
    expect(locked.process.label).toBe('已锁定');
    expect(locked.task.label).toBe('失败');
    expect(locked.result.label).toBe('未出视频');
  });

  it('缺人物定妆与缺首帧只生成 warning，不抛错也不阻断', () => {
    const warnings = referenceWarnings(
      makeScript({ characterIds: ['c1'] }),
      [makeCharacter({ id: 'c1', currentVersionId: null })],
      [makeSubshot({ firstFrameVersionId: null })],
    );

    expect(warnings).toEqual(
      expect.arrayContaining([
        expect.stringContaining('缺少定妆图'),
        expect.stringContaining('尚未出首帧'),
      ]),
    );
  });

  it('解析素材拖拽载荷并拒绝非图片素材', () => {
    const image = parseDroppedAsset(
      JSON.stringify({
        assetId: 'asset-1',
        assetVersionId: 'av-1',
        kind: 'image',
        name: '入口首帧',
        thumbnailUrl: '/asset-versions/av-1/thumbnail',
      }),
    );
    expect(image).toEqual({
      ok: true,
      asset: expect.objectContaining({
        assetId: 'asset-1',
        assetVersionId: 'av-1',
        kind: 'image',
      }),
    });

    expect(
      parseDroppedAsset(
        JSON.stringify({
          assetId: 'asset-2',
          assetVersionId: 'av-2',
          kind: 'video',
          name: '运镜参考',
        }),
      ),
    ).toEqual({
      ok: false,
      message: '关键帧格只接受图片素材。',
    });
    expect(parseDroppedAsset('not-json').ok).toBe(false);
  });

  it('稳定编号、筛选与 600ms 防抖常量符合约定', () => {
    expect(scriptLabel(2, 1)).toBe('02-01');
    expect(subshotLabel(2, 1, 3)).toBe('02-01-3');
    expect(INLINE_SAVE_DEBOUNCE_MS).toBe(600);

    const scripts = [
      makeScript({ id: 's1', subshotCount: 0 }),
      makeScript({ id: 's2', subshotCount: 2, locked: true }),
      makeScript({
        id: 's3',
        subshotCount: 1,
        currentVideoVersionId: 'av-video',
      }),
    ];
    expect(filterScripts(scripts, 'pending').map((item) => item.id)).toEqual([
      's1',
    ]);
    expect(filterScripts(scripts, 'locked').map((item) => item.id)).toEqual([
      's2',
    ]);
    expect(filterScripts(scripts, 'video').map((item) => item.id)).toEqual([
      's3',
    ]);
  });
});
