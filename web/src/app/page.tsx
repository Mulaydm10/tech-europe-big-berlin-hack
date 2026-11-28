import Link from "next/link";
import { OpenHelp } from "@/components/help-widget";
import { Logo } from "@/components/logo";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { Button } from "@/components/ui/button";

const hero = [
  {
    src: "https://arbio.com/media/pages/media-library/ea2114c3ee-1781009796/interior-red-accents-800x.webp",
    alt: "Bright living room with a marble shelf and red accents",
  },
  {
    src: "https://arbio.com/media/pages/media-library/89a6aaab64-1781009796/leipzig-apartment-800x.webp",
    alt: "Seating corner in a Leipzig apartment with a pink chair",
  },
  {
    src: "https://arbio.com/media/pages/media-library/1b37224d90-1781009796/greek-house-sky-800x.webp",
    alt: "White holiday house against a blue sky",
  },
];

const quotes = [
  ["Perfect for a short trip. Plenty of space, everything there, and the metro at the door.", "Rebecca", "Guest in Vienna"],
  ["More bookings, faster replies, numbers we can actually see. We should have switched sooner.", "Andrea K.", "Owner, Bavaria"],
  ["Thousands of price changes a day. Rates up 22%, and I did not spend another minute on it.", "Markus W.", "8 apartments, Berlin"],
  ["Leaving a few of our old holiday flats let us shape the portfolio, and take the gain with us.", "Hendrik Kuhlmann", "Apartment owner"],
  ["Bright, well equipped, self check-in with no one to wait for. That is the stay.", "Maria", "Family"],
];

export default function HomePage() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="pt-16 pb-8 sm:pt-24">
          <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 lg:flex-row lg:items-end lg:justify-between lg:px-6">
            <h1 className="text-ink" aria-label="Arbio">
              <Logo className="h-20 w-auto sm:h-28 lg:h-36" />
            </h1>
            <p className="max-w-md text-2xl leading-tight sm:text-3xl">
              AI property management for vacation rentals.
            </p>
          </div>
          <div className="mt-10 flex gap-3 overflow-x-auto px-4 pb-2 lg:px-6">
            {hero.map((image) => (
              <img
                key={image.src}
                src={image.src}
                alt={image.alt}
                className="h-64 w-auto shrink-0 rounded-card object-cover sm:h-80 lg:h-[28rem]"
              />
            ))}
          </div>
          <p className="mx-auto mt-16 max-w-3xl px-4 text-center text-2xl leading-snug sm:text-4xl sm:leading-tight">
            Arbio combines hospitality with tech. AI in the background. People in the foreground. Guests feel at home. When something breaks, the help button already knows the apartment.
          </p>
        </section>

        <section id="owners" className="mx-auto max-w-6xl px-4 py-16 lg:px-6">
          <div className="overflow-hidden rounded-card bg-mist p-3 sm:p-6">
            <img
              src="https://arbio.com/media/pages/media-library/a822ea1081-1781009796/arbio-owner-portal-chat-1200x.webp"
              alt="Arbio owner portal with revenue, occupancy and a chat"
              className="w-full rounded-xl bg-white"
            />
          </div>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Button asChild>
              <Link href="/desk">Open the desk</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/#demo">Book a demo</Link>
            </Button>
          </div>
        </section>

        <section className="mx-auto grid max-w-6xl gap-4 px-4 py-8 lg:px-6">
          <article className="grid gap-8 rounded-card bg-mist p-6 sm:p-10 lg:grid-cols-2 lg:items-center">
            <div>
              <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">Operations</p>
              <h2 className="mt-4 text-3xl leading-none sm:text-5xl">Less effort. More of the case.</h2>
              <p className="mt-6 text-lg leading-7">
                A ticket knows whether it belongs to this stay, the apartment, or the whole building. When a second guest reports the same fault, the ticket widens. It does not multiply.
              </p>
              <div className="mt-8">
                <Button asChild>
                  <Link href="/desk">See the queue</Link>
                </Button>
              </div>
            </div>
            <img
              src="https://arbio.com/media/pages/media-library/9aeed38aae-1781009796/red-cupboard-800x.webp"
              alt="Terracotta cupboard in a furnished apartment"
              className="h-72 w-full rounded-card object-cover sm:h-96"
            />
          </article>
          <article className="grid gap-8 rounded-card bg-ink p-6 text-white sm:p-10 lg:grid-cols-2 lg:items-center">
            <div>
              <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink">Communication</p>
              <h2 className="mt-4 text-3xl leading-none sm:text-5xl">Answered in the guest&apos;s language.</h2>
              <p className="mt-6 text-lg leading-7 text-white/80">
                Wi-Fi, the door code, a late checkout, an extra towel. Those never wait for a person. Hot water, a dirty arrival, a smell of gas: a person gets the case already written, and the guest hears only the next true thing.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <OpenHelp className="inline-flex h-10 items-center rounded-lg bg-lime px-4 font-mono text-[11px] uppercase tracking-[0.08em] text-ink" stay="lena">
                  Open help
                </OpenHelp>
                <Button asChild variant="secondary">
                  <Link href="/stay">I have a reservation</Link>
                </Button>
              </div>
            </div>
            <img
              src="https://arbio.com/media/pages/media-library/813f5a26d5-1781009796/girl-reading-on-couch-800x.webp"
              alt="Guest reading with a coffee by the window"
              className="h-72 w-full rounded-card object-cover sm:h-96"
            />
          </article>
          <article className="grid gap-8 rounded-card bg-mist p-6 sm:p-10 lg:grid-cols-2 lg:items-center">
            <div>
              <p className="inline-flex rounded-md bg-lime px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em]">The playbook</p>
              <h2 className="mt-4 text-3xl leading-none sm:text-5xl">The next move used to live in someone&apos;s head.</h2>
              <p className="mt-6 text-lg leading-7">
                Which team, when to stop guiding, what the guest is allowed to hear. That is a playbook. When the desk teaches it, the next identical case already knows.
              </p>
              <div className="mt-8">
                <Button asChild variant="secondary">
                  <Link href="/desk">Teach a case</Link>
                </Button>
              </div>
            </div>
            <img
              src="https://arbio.com/media/pages/media-library/3cdc2da2ae-1781009796/zell-am-see-apartment-800x.webp"
              alt="Apartment with a fireplace and a view"
              className="h-72 w-full rounded-card object-cover sm:h-96"
            />
          </article>
        </section>

        <section className="px-4 py-16">
          <div className="relative mx-auto h-[28rem] max-w-6xl overflow-hidden rounded-card">
            <img
              src="https://arbio.com/media/pages/media-library/3449664f96-1781009796/girl-car-window-1200x.webp"
              alt="Woman leaning from a car window in warm evening light"
              className="absolute inset-0 h-full w-full object-cover"
            />
            <div className="absolute inset-0 bg-black/35" />
            <h2 className="relative flex h-full items-center justify-center px-6 text-center text-4xl leading-none text-white sm:text-6xl">
              Smart operations. A guest who is not left waiting.
            </h2>
          </div>
        </section>

        <section className="overflow-hidden py-8">
          <div className="marquee-track flex w-max gap-4 px-4">
            {[...quotes, ...quotes].map(([quote, name, role], index) => (
              <figure key={`${name}-${index}`} className="flex h-64 w-80 shrink-0 flex-col justify-between rounded-card bg-mist p-6 sm:h-72 sm:w-96">
                <blockquote className="text-lg leading-6">“{quote}”</blockquote>
                <figcaption>
                  <p className="font-mono text-[11px] uppercase tracking-[0.08em]">{name}</p>
                  <p className="mt-1 font-mono text-[11px] uppercase tracking-[0.08em] text-muted">{role}</p>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 py-8 lg:px-6">
          <article className="rounded-card bg-lime p-6 sm:p-10">
            <p className="font-mono text-[11px] uppercase tracking-[0.08em]">A guest who needs a person</p>
            <h2 className="mt-4 max-w-3xl text-3xl leading-none sm:text-5xl">Jonas is outside, and another code will not open the door.</h2>
            <p className="mt-6 max-w-2xl text-lg leading-7">
              Jonas Berger checks in today at Hopsagasse 8 in Vienna. He is in the rain. The keypad flashes red and ignores the code. He wrote in German. Arbio does not send 1908 again. It tells him the local team is coming, and opens an urgent case that nobody owns yet. Lukas Berger has to take it and say when he will be at the green street door.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button asChild>
                <Link href="/stay?stay=jonas">Jonas&apos;s trip</Link>
              </Button>
              <Button asChild variant="secondary">
                <Link href="/desk">The case on the desk</Link>
              </Button>
            </div>
          </article>
        </section>

        <section id="about" className="mx-auto max-w-6xl px-4 py-16 lg:px-6">
          <h2 className="text-4xl leading-none sm:text-5xl">Arbio in numbers</h2>
          <dl className="mt-10 grid grid-cols-2 gap-8 sm:grid-cols-4">
            {[
              ["20", "Locations"],
              ["500", "Apartments"],
              ["+50", "Businesses acquired"],
              ["+60", "People"],
            ].map(([value, label]) => (
              <div key={label}>
                <dt className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted">{label}</dt>
                <dd className="mt-2 text-4xl leading-none sm:text-5xl">{value}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="demo" className="bg-ink text-white">
          <div className="mx-auto grid max-w-6xl gap-10 px-4 py-16 lg:grid-cols-2 lg:px-6">
            <div>
              <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-lime">Book a demo</p>
              <h2 className="mt-4 text-4xl leading-none sm:text-5xl">Two sides of the same stay.</h2>
              <p className="mt-6 text-lg leading-7 text-white/75">
                Guests use the help button on this site. The team uses the desk. Sample apartments, sample reservations, and a playbook you can teach in the room.
              </p>
            </div>
            <div className="flex flex-col justify-end gap-3 sm:flex-row lg:items-end lg:justify-end">
              <OpenHelp className="inline-flex h-10 items-center justify-center rounded-lg bg-lime px-4 font-mono text-[11px] uppercase tracking-[0.08em] text-ink" stay="mara">
                Report a problem
              </OpenHelp>
              <Button asChild variant="secondary">
                <Link href="/desk">Open the desk</Link>
              </Button>
            </div>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
