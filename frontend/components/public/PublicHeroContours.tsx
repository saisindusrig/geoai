export interface PublicHeroContoursProps {
  viewBox?: string;
  opacity?: number;
  count?: number;
  className?: string;
}

export function PublicHeroContours({
  viewBox = "0 0 1440 360",
  opacity,
  count = 10,
  className,
}: PublicHeroContoursProps) {
  const paths = Array.from({ length: count }, (_, i) => {
    const y = 26 + i * 32;
    return `M-40 ${y + 32} Q280 ${y - 38 + (i % 3) * 14} 660 ${y + 16} T1280 ${y - 16} T1600 ${y + 22}`;
  });

  const combinedClassName = className
    ? `sc-pub-contours ${className}`
    : "sc-pub-contours";

  return (
    <svg
      className={combinedClassName}
      viewBox={viewBox}
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      style={opacity !== undefined ? { opacity } : undefined}
    >
      {paths.map((d, index) => (
        <path
          key={index}
          d={d}
          fill="none"
          stroke="#0f766e"
          strokeWidth="1"
          strokeOpacity={index % 3 === 0 ? "0.14" : "0.08"}
        />
      ))}
    </svg>
  );
}

export default PublicHeroContours;
