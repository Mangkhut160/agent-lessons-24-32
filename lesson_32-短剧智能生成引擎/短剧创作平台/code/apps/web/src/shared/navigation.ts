import type { IconName } from '@/shared/components/Icon';

export interface ProjectModule {
  segment: 'script' | 'characters' | 'storyboard' | 'video' | 'canvas';
  label: string;
  icon: IconName;
}

export const projectModules: readonly ProjectModule[] = [
  { segment: 'script', label: '剧本', icon: 'script' },
  { segment: 'characters', label: '角色', icon: 'characters' },
  { segment: 'storyboard', label: '分镜', icon: 'storyboard' },
  { segment: 'video', label: '视频', icon: 'video' },
  { segment: 'canvas', label: '画布', icon: 'canvas' },
];

export function projectModulePath(
  projectId: string,
  segment: ProjectModule['segment'],
): string {
  return `/p/${encodeURIComponent(projectId)}/${segment}`;
}
