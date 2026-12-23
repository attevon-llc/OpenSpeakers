import React from 'react';
import useBaseUrl from '@docusaurus/useBaseUrl';
import Screenshot from '@site/src/components/Screenshot';
import Lightbox from '@site/src/components/Lightbox';
import screenshots from '@site/src/data/screenshots.json';
import styles from './styles.module.css';

type ShowcaseItem = {name: string; alt: string; caption?: string};

/**
 * Data-driven showcase of `src/data/screenshots.json`. Each slot degrades to
 * the `<Screenshot>` pending placeholder until the file exists under
 * `static/img/screenshots/`. One shared `Lightbox` pages through every image
 * with the arrow keys.
 */
export default function ScreenshotShowcase({
  heading = 'See it in action',
  items = screenshots,
  note,
}: {
  heading?: string;
  items?: ShowcaseItem[];
  note?: React.ReactNode;
}): React.JSX.Element {
  const [openIndex, setOpenIndex] = React.useState<number | null>(null);
  const base = useBaseUrl('img/screenshots/');
  const images = items.map((s) => ({src: `${base}${s.name}`, alt: s.alt, caption: s.caption}));

  return (
    <section className={styles.section}>
      <div className="container">
        <h2 className={styles.heading}>{heading}</h2>
        <div className={styles.grid}>
          {items.map((s, i) => (
            <Screenshot
              key={s.name}
              name={s.name}
              alt={s.alt}
              caption={s.caption}
              onOpen={() => setOpenIndex(i)}
            />
          ))}
        </div>
        {note ? <p className={styles.note}>{note}</p> : null}
      </div>
      {openIndex !== null ? (
        <Lightbox
          images={images}
          index={openIndex}
          onClose={() => setOpenIndex(null)}
          onIndexChange={setOpenIndex}
        />
      ) : null}
    </section>
  );
}
