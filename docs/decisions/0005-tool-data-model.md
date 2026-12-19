# 5. Tools record their own data model per series

**Status:** accepted (format 0.2). Moved into the RO-Crate on 2026-12-17.

## Context

A tool should be able to export to MAVA and import again, any number of times,
without losing information. That breaks when several internal data models of one
tool map to the same MAVA series type: after export the tool cannot tell which
of its models a series came from.

## Decision

A series may carry a **tool data model**: one entry per tool, under the tool's
name, whose content that tool defines. On export a tool writes its own entry. On
import it reads it to restore its original model. Tools ignore other tools'
entries and keep them unchanged when they rewrite a package.

In `ro-crate-metadata.json` each entry is a `ToolDataModel` entity with
`toolName` and `toolDataModelMetadata`. The metadata is JSON written as text
(typed `rdf:JSON`), because an RO-Crate holds no nested objects. RO-Crate asks
every entity for a schema.org type and a name, so the entity is also a
`StructuredValue` (structured data belonging to the series), named "<tool> data
model".

## Consequences

- Lossless round trips for tools that use it. Other tools ignore it.
- The profile checks the tool name and that the metadata is JSON text. The
  writer and the reader check that it is a JSON object.
- Open: recording the tools once per package as well.
