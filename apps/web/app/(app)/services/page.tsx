"use client";

import SplitText from "@/components/SplitText";
import { useState } from "react";
import { Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad, words } from "@/lib/use-load";

export default function Services() {
  const { data, error, reload } = useLoad<Schema<"ServiceOut">[]>("/service-profiles");
  const [problem, setProblem] = useState("");

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    try {
      await api("/service-profiles", {
        method: "POST",
        body: {
          name: f.get("name"),
          description: f.get("description"),
          target_industries: words(f.get("target_industries")),
          coverage: words(f.get("coverage")),
          problems_solved: words(f.get("problems_solved")),
          excluded_industries: words(f.get("excluded_industries")),
          ideal_customer: f.get("ideal_customer"),
          preferred_size: f.get("preferred_size"),
          pricing_range: f.get("pricing_range") || null,
        },
      });
      form.reset();
      setProblem("");
      reload();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  return (
    <>
      <SplitText tag="h1" text="Services you sell" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <Problem message={error} />
      <div className="split">
      <div className="grid gap-6">
      {data?.map((s) => (
        <section key={s.id} className="panel">
          <h2 className="font-extrabold">{s.name}</h2>
          <p className="text-sm">{s.description}</p>
        </section>
      ))}
      </div>
      <form onSubmit={save} className="panel grid gap-3">
        <h2 className="text-xl font-extrabold">Add a service</h2>
        <Field label="Service name" name="name" required maxLength={200} />
        <Field label="Description" name="description" area required maxLength={4000} />
        <Field label="Target industries (comma separated)" name="target_industries" />
        <Field label="Cities covered (comma separated)" name="coverage" />
        <Field label="Problems it solves (comma separated)" name="problems_solved" />
        <Field label="Ideal customer" name="ideal_customer" />
        <Field label="Preferred business size" name="preferred_size" />
        <Field label="Excluded industries (comma separated)" name="excluded_industries" />
        <Field label="Price range (optional)" name="pricing_range" />
        <Problem message={problem} />
        <Button type="submit">Save service</Button>
      </form>
      </div>
    </>
  );
}
