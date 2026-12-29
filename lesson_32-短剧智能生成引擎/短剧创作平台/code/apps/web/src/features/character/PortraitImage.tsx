import { useEffect, useState } from 'react';

import { Icon } from '@/shared/components/Icon';

interface PortraitImageProps {
  src: string | null;
  alt: string;
  imageClassName?: string;
  placeholderClassName?: string;
  loading?: 'eager' | 'lazy';
}

export function PortraitImage({
  src,
  alt,
  imageClassName = 'h-full w-full object-contain',
  placeholderClassName = 'h-full w-full',
  loading = 'lazy',
}: PortraitImageProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!src || failed) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={`flex items-center justify-center bg-subtle text-faint ${placeholderClassName}`}
      >
        <Icon name="characters" className="h-8 w-8" />
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      loading={loading}
      onError={() => setFailed(true)}
      className={imageClassName}
    />
  );
}
