import Link from "next/link";
import { STAY_BY_UNIT, UNITS } from "@/lib/catalog";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

export default function ApartmentsPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-6xl px-4 py-12 lg:px-6">
        <p className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted">Sample portfolio</p>
        <h1 className="mt-3 max-w-2xl text-4xl leading-none sm:text-6xl">Apartments you can actually ask for help in.</h1>
        <p className="mt-6 max-w-xl text-lg leading-7 text-ink/80">
          Six stays, standing in for the hundreds. Pick one, then use Help. The desk on the other side sees the same conversation.
        </p>
        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {UNITS.map((unit) => (
            <Link
              key={unit.id}
              href={`/stay?stay=${STAY_BY_UNIT[unit.id]}`}
              className="group overflow-hidden rounded-card bg-mist"
            >
              <img src={unit.image} alt="" className="h-52 w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]" />
              <div className="p-5">
                <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
                  {unit.city} · {unit.district}
                </p>
                <h2 className="mt-2 text-2xl leading-none">{unit.name}</h2>
                <p className="mt-3 text-sm text-ink/70">
                  {unit.bedrooms} bedroom · {unit.maxGuests} guests · {unit.sqm} m²
                </p>
                <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.08em]">View the stay</p>
              </div>
            </Link>
          ))}
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
