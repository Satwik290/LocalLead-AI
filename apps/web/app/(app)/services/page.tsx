"use client";

import { useState } from "react";
import { Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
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
      <h1 className="text-2xl font-semibold">Services you sell</h1>
      <Problem message={error} />
      {data?.map((s) => (
        <Card key={s.id}>
          <CardHeader>
            <h2 className="font-semibold">{s.name}</h2>
          </CardHeader>
          <CardContent className="text-sm">{s.description}</CardContent>
        </Card>
      ))}
      <form onSubmit={save} className="grid gap-3 sm:max-w-xl">
        <h2 className="text-lg font-semibold">Add a service</h2>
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
    </>
  );
}
