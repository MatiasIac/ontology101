# Forma

Forma is a local ontology workbench built around a small library. Define a type of thing, describe how it can connect to another type, add records, and see exactly how a question becomes a database result.

![Forma's graph explorer showing six library classes and the definition of a Work](docs/library-ontology.png)

## Run with Docker

From this directory, with Docker running, use:

```sh
docker compose up --build -d
```

Open **[Forma at localhost:8787](http://localhost:8787)**. Docker Compose runs the web app and SQLite together, runs Ollama on the private Compose network, and starts a one-time model downloader. The first launch needs internet access for the container images and the roughly 986 MB model. The default model runs on CPU. The explorer, path builder, and saved examples work while the model downloads. The status in the header indicates when Ollama is ready.

```sh
docker compose logs -f model-init  # Follow the initial download
docker compose down               # Stop and keep your graph and model
docker compose up -d               # Start again with your saved data
```

You can set `FORMA_PORT=8788` or `OLLAMA_MODEL=qwen2.5:3b`, for example, in a project-local `.env` file before running Compose. The default is [Qwen2.5 1.5B](https://ollama.com/library/qwen2.5:1.5b). The SQLite database and model weights live in separate Docker volumes. The source tree contains neither. After the initial downloads, normal use is local. If the model download is interrupted, run `docker compose run --rm model-init` once connectivity is restored.

## A five-minute experiment

1. In **Explorer → Definitions**, select **Copy**. Its definition describes one physical item. The **held at** relationship says a copy can connect to a **Branch**. Switch to **Records** and inspect **Copy 1001** to see a concrete example. The collection and branch holdings are illustrative.
2. In **Query lab → Examples**, run **How many copies of A Wizard of Earthsea does the library hold?** The starting library returns **3**. Follow the path from the work to its editions and then their copies. Inspect the executed SQL and its bound values. The question counts distinct physical copies across editions.
3. In **Explorer → Add to graph**, add a **Record** named **Copy 2001** of class **Copy**. Run the same query. It still returns **3**. The new record exists, but nothing yet connects it to the work.
4. Add a **Fact** with **Copy 2001** as the source, **copy of** as the relationship, and **A Wizard of Earthsea · Paperback** as the target. Run the query again. It now returns **4**. A single new fact changed the answer.
5. Try **Ask Ollama** with “Which branches hold A Wizard of Earthsea?” Inspect the model’s chosen path and compare it with the saved example. Try a different title from the collection. Exact record names work best with the small model.

Open the [Database tab](http://localhost:8787/#database) to see the library catalog. Each row represents one physical copy. The catalog combines titles, authors, and branches from the graph with shelf locations, acquisition costs in USD, and loan status from ordinary SQLite tables. The sample inventory, members, and borrowing history are fictional.

For example, look up **Copy 1001** in the catalog, then open `inventory` to see its acquisition date and cost. Open `loans` to see who borrowed it and when it was due. A missing return date identifies an open loan. Adding a copy in Explorer makes it appear in the catalog immediately; its inventory fields stay empty until corresponding inventory data exists.

The ontology tables are available in the same browser. `classes` and `properties` hold definitions, `entities` holds records such as **Copy 2001**, and `facts` connects their IDs. The Query lab traverses these graph relationships. The Database tab also lets you inspect values stored outside the graph.

To create a new definition, add a class called **Event**, then a relationship called **hosted at** from **Event** to **Branch**. Add an **Evening reading** event and a fact connecting it to **Central Library**. In the **Query lab** path builder, start at that event, follow **hosted at**, and run the path. Your new class and relationship are immediately queryable.

To have the model draft a definition, choose **Add to graph → Draft with Ollama** and enter “Add a Publisher that publishes Editions.” Review the proposed class, the wording of the relationship, and especially the order of its endpoints. You can edit the preview before saving the class and its relationship together. Then add individual publishers and connect them to the editions they published.

## What executes

| Part | Role |
| --- | --- |
| Definitions | Classes and directed relationships describe the graph's vocabulary. Each relationship specifies the permitted source and target classes. Descriptions give people and the planner context. |
| Records and facts | A record belongs to a class. A fact connects two records using a defined relationship. SQLite stores both, and the application checks their types when you edit the graph. |
| Local model | Ollama can draft a class and relationship for review. For a natural-language question, Forma finds named records, identifies whether to list or count, and builds candidate paths from the current definitions. Ollama returns a choice from those paths or signals that the question is unsupported. Saved examples and hand-built paths supply a plan directly. |
| Query execution | Python checks the path against the definitions, builds a parameterized, read-only SQL query, and executes it in SQLite. The trace shows the path, SQL, bound values, and rows from that execution. |

In **Query lab → Execution trace**, switch between **Summary** and **Full trace** at any point during or after a run. For example, ask Ollama “Which branches hold A Wizard of Earthsea?” and open **Full trace**. Read **User prompt** to see the definitions and candidate paths the model received, then **Assistant output** to see its exact reply before Forma parses it. The console also includes both raw HTTP bodies. Follow **Selected plan**, **Compiled SQL**, and **Query results** to see how the choice becomes rows. Examples and hand-built paths start with their supplied plan and show the same SQL execution steps.

Each event shows elapsed time from the start of the request. Use **Jump to step** to go straight to a prompt, reply, or result. If a query fails, the console keeps the steps leading up to the error. **Copy trace** copies the current transcript. Starting another query clears it.

This example implements a small typed graph. Its explicit rules cover class membership and relationship endpoints. Free-text descriptions guide interpretation. Changing a description alone does not add a fact or enforce a new rule. Natural-language planning supports short relationship paths and simple list/count questions. A small model can still choose an unintended path, so the trace and manual builder are part of the experiment.

## Source and checks

- `engine.py` defines storage, seed data, editing rules, and SQL compilation.
- `library_data.py` adds the sample inventory, members, loans, and catalog view to fresh and existing Forma databases.
- `database.py` reads SQLite table definitions and pages through their rows for the Database tab.
- `planner.py` defines saved examples and integrates with the local Ollama API.
- `server.py` serves the web interface and JSON API.
- `web/` contains the browser interface and graph visualization.
- `compose.yaml` and `Dockerfile` define the local runtime.

Run the tests in a disposable container from this directory:

```sh
docker compose run --rm --no-deps --volume .:/src:ro --workdir /src web python -m unittest discover -v
```
