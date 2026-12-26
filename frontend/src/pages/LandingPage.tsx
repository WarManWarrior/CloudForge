import { Check, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../app/auth";
import { dollars, monthlyCost } from "../app/cost";
import { usePageTitle } from "../app/pageTitle";
import { Brand } from "../components/Brand";
import { cpuLabel, memoryLabel } from "../components/deploy/sizes";

// A dry run of the bundled FastAPI benchmark: 256 CPU, 512 MiB, one task.
const example = monthlyCost(256, 512, 1);

const sizes = [
  { cpu: 256, memory: 512, name: "Small" },
  { cpu: 512, memory: 1024, name: "Medium" },
  { cpu: 1024, memory: 2048, name: "Large" },
];

const stages = [
  { title: "Read the code", body: "Finds the framework, every route, the port, and the settings your app expects.", output: "A list of routes" },
  { title: "Write the files", body: "Makes a first version of the container image, build pipeline, and infrastructure code.", output: "Dockerfile, CI workflow, Terraform" },
  { title: "Test in a sandbox", body: "Builds the app, starts it away from the internet, and sends it requests.", output: "CPU, memory, and startup time" },
  { title: "Correct the sizes", body: "Compares what the code suggested with what the test measured.", output: "Final files" },
  { title: "Plan, then deploy", body: "Shows the resources and cost. You confirm the account and region before anything is created.", output: "A public address on ECS Fargate" },
];

const exampleRoutes = [
  { path: "GET /health", estimated: 0.5, measured: 0.7 },
  { path: "GET /v1/charges", estimated: 9, measured: 12 },
  { path: "POST /v1/reports", estimated: 54, measured: 41 },
];

const checks = [
  { name: "Terraform is valid" },
  { name: "No AWS keys in the code", failure: "Found an access key in main.tf. Remove it, then create a new plan." },
  { name: "No SSH open to the internet" },
  { name: "Names and tags follow the policy" },
];

const resourceGroups = [
  { name: "Containers", items: ["ECS cluster", "ECS service", "Task definition"] },
  { name: "Public address", items: ["Application load balancer", "HTTP listener", "Target group"] },
  { name: "Network rules", items: ["Load balancer security group", "Container security group", "Four traffic rules between them"] },
  { name: "Images and logs", items: ["ECR image repository", "CloudWatch log group"] },
  { name: "Permissions", items: ["Role that starts containers", "Its AWS policy", "Role your app runs as"] },
];

const hostCommands = `git clone https://github.com/WarManWarrior/CloudForge.git
cd CloudForge
./scripts/aws/launch-host.sh`;

export function LandingPage() {
  const { user } = useAuth();
  usePageTitle("Deploy your backend to your own AWS account");
  const primary = user ? "/projects" : "/signup";
  const primaryLabel = user ? "Open workspace" : "Create your workspace";

  return (
    <div className="public-page">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <header className="public-nav">
        <Brand />
        <nav className="public-nav-links" aria-label="Product">
          <a href="#cost">Cost</a>
          <a href="#how">How it works</a>
          <a href="#checks">Checks</a>
          <a href="#aws">AWS access</a>
        </nav>
        <div className="public-nav-actions">
          {user ? (
            <Link className="button button-primary" to="/projects">Open workspace</Link>
          ) : (
            <>
              <Link className="public-link" to="/login">Sign in</Link>
              <Link className="button button-primary" to="/signup">Get started</Link>
            </>
          )}
        </div>
      </header>

      <main id="main-content" tabIndex={-1}>
        <section className="public-hero" aria-labelledby="hero-title">
          <div>
            <h1 id="hero-title">Know the bill before you deploy</h1>
            <p className="public-lede">
              CloudForge turns your backend repository into checked Terraform and runs it in your own AWS
              account. You see every resource and the monthly cost first.
            </p>
            <div className="public-hero-actions">
              <Link className="public-button public-button-primary button" to={primary}>{primaryLabel}</Link>
              <a className="public-button public-button-secondary button" href="#cost">Try a cost estimate</a>
            </div>
          </div>
          <div className="plan-window" role="group" aria-label="Example deployment plan">
            <header><strong>payments-api</strong><span>Example plan</span></header>
            <div className="plan-cost">
              <strong>{dollars(example.total)}</strong>
              <span>a month with one small task</span>
            </div>
            <dl className="plan-facts">
              <div><dt>Resources to create</dt><dd>17</dd></div>
              <div><dt>Checks</dt><dd className="is-ok">All passed</dd></div>
              <div><dt>Runs on</dt><dd>ECS Fargate, us-east-1</dd></div>
              <div><dt>Created so far</dt><dd>Nothing</dd></div>
            </dl>
          </div>
        </section>

        <CostDemo />

        <section className="public-section" id="how">
          <h2>From repository to your account</h2>
          <p>Every step leaves something you can read, and your code isn&apos;t changed.</p>
          <ol className="flow-list">
            {stages.map((stage) => (
              <li key={stage.title}>
                <h3>{stage.title}</h3>
                <p>{stage.body}</p>
                <code>{stage.output}</code>
              </li>
            ))}
          </ol>
        </section>

        <div className="section-raised">
          <section className="public-section sizing">
            <figure className="scaling-figure" aria-label="Example of estimated and measured CPU time for three routes">
              <ul className="route-bars">
                {exampleRoutes.map((route) => (
                  <li key={route.path}>
                    <code>{route.path}</code>
                    <RouteBar label="From code" value={route.estimated} />
                    <RouteBar label="Measured" value={route.measured} measured />
                  </li>
                ))}
              </ul>
              <figcaption>Example numbers: CPU milliseconds per request.</figcaption>
            </figure>
            <div>
              <h2>Every route gets its own size</h2>
              <p>
                A health check and a report don&apos;t cost the same. CloudForge estimates each route from its
                code, then corrects the estimate with what it measures in the sandbox.
              </p>
              <p className="fine">
                If your app can&apos;t start in the sandbox, you get the estimates and the startup log, clearly
                marked as not measured.
              </p>
            </div>
          </section>
        </div>

        <CheckReport />

        <div className="section-raised">
          <section className="public-section">
            <h2>17 resources, all in your account</h2>
            <p>This is everything a deployment creates. Destroy removes them again.</p>
            <div className="resource-groups">
              {resourceGroups.map((group) => (
                <section key={group.name}>
                  <h3>{group.name}</h3>
                  <ul>{group.items.map((item) => <li key={item}>{item}</li>)}</ul>
                </section>
              ))}
            </div>
          </section>
        </div>

        <section className="public-section public-split">
          <div>
            <h2>Adds tasks before you need them</h2>
            <p>
              A new container takes time to start. CloudForge follows the trend in your traffic and asks for
              the next task early, within the limits you set. You can pause it at any time.
            </p>
          </div>
          <ScalingFigure />
        </section>

        <div className="section-raised">
          <section className="public-section public-split" id="aws">
            <div>
              <h2>You keep the keys</h2>
              <p>
                CloudForge never asks for an AWS access key. It uses one role that you create, and AWS bills
                you directly.
              </p>
              <Link className="public-button public-button-secondary button" to={user ? "/aws" : "/signup"}>
                {user ? "Open the AWS guide" : "Sign up for the AWS guide"}
              </Link>
            </div>
            <ol className="setup-list">
              <li><strong>Create an AWS account</strong><span>Or use one you have. The guide covers both.</span></li>
              <li><strong>Protect it</strong><span>Turn on multi-factor sign-in for the root user and set a budget alert.</span></li>
              <li><strong>Launch the CloudForge role</strong><span>The stack opens in AWS with its settings filled in.</span></li>
              <li><strong>Remove it when you like</strong><span>Delete the stack and CloudForge loses access.</span></li>
            </ol>
          </section>
        </div>

        <section className="public-section">
          <h2>Works with what you have</h2>
          <p className="framework-list">
            FastAPI, Flask, Express, <span>Django, Spring Boot, Go, Next.js, or your own Dockerfile.</span>
          </p>
          <p className="fine">
            CloudForge estimates each route&apos;s size for FastAPI, Flask, and Express. The others get
            container-level sizing.
          </p>
        </section>

        <div className="section-raised">
          <section className="public-section public-split">
            <div>
              <h2>Host it yourself</h2>
              <p>
                CloudForge runs on one server. Open AWS CloudShell in any account and run three commands.
              </p>
              <p className="fine">The server costs money for as long as it runs.</p>
            </div>
            <pre className="shell-block" tabIndex={0} aria-label="Commands to host CloudForge"><code>{hostCommands}</code></pre>
          </section>
        </div>

        <section className="public-band">
          <div>
            <h2>See the plan before you pay</h2>
            <Link className="public-button button" to={primary}>{primaryLabel}</Link>
          </div>
        </section>
      </main>

      <footer className="public-footer">
        <Brand />
        <p>You pay AWS directly for the resources you deploy.</p>
      </footer>
    </div>
  );
}

function CostDemo() {
  const [size, setSize] = useState(sizes[0]);
  const [tasks, setTasks] = useState(1);
  const cost = monthlyCost(size.cpu, size.memory, tasks);
  const lines = [
    { label: "Containers", value: cost.containers },
    { label: "Load balancer", value: cost.loadBalancer },
    { label: "Public IP addresses", value: cost.publicIps },
    { label: "Images and logs", value: cost.imagesAndLogs },
  ];
  return (
    <div className="section-raised">
      <section className="public-section" id="cost">
        <h2>Change the size. Watch the bill.</h2>
        <p>The same formula prices every dry run.</p>
        <div className="cost-demo">
          <div className="cost-controls">
            <fieldset>
              <legend>Size of one task</legend>
              <div className="size-options">
                {sizes.map((item) => (
                  <label className="size-option" key={item.name}>
                    <input type="radio" name="task-size" checked={item === size} onChange={() => setSize(item)} />
                    <span>{item.name}</span>
                    {cpuLabel(item.cpu)}, {memoryLabel(item.memory)}
                  </label>
                ))}
              </div>
            </fieldset>
            <label className="task-control">
              <span>Tasks running <strong>{tasks}</strong></span>
              <input
                type="range"
                min={1}
                max={10}
                value={tasks}
                aria-label="Tasks running"
                onChange={(event) => setTasks(Number(event.target.value))}
              />
            </label>
          </div>
          <div className="cost-result">
            <output aria-live="polite">{dollars(cost.total)}</output>
            <p>a month, running all day</p>
            <dl className="cost-lines">
              {lines.map((line) => (
                <div className="cost-line" key={line.label}>
                  <dt>{line.label}</dt>
                  <dd>{dollars(line.value)}</dd>
                  <i aria-hidden="true"><b style={{ width: `${(line.value / cost.total) * 100}%` }} /></i>
                </div>
              ))}
            </dl>
            <p className="fine">
              An estimate from AWS list prices in us-east-1, with light traffic. Data transfer and tax are not
              included.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

function RouteBar({ label, value, measured = false }: { label: string; value: number; measured?: boolean }) {
  return (
    <span className="route-bar">
      {label}
      <i className={measured ? "is-measured" : undefined} style={{ width: `${(value / 54) * 100}%` }} aria-hidden="true" />
      <b>{value} ms</b>
    </span>
  );
}

function CheckReport() {
  const [failing, setFailing] = useState(false);
  return (
    <section className="public-section public-split" id="checks">
      <div>
        <h2>A failed check stops the deployment</h2>
        <p>
          The report comes with every plan. If a tool isn&apos;t available, the report says so. It never
          counts as a pass.
        </p>
        <div className="report-switch" role="group" aria-label="Example report">
          <button type="button" aria-pressed={!failing} onClick={() => setFailing(false)}>Show a pass</button>
          <button type="button" aria-pressed={failing} onClick={() => setFailing(true)}>Show a failure</button>
        </div>
      </div>
      <div className={failing ? "report report-fail" : "report report-pass"} role="status" aria-label="Example check report">
        <div className="report-result">
          {failing ? <X size={24} aria-hidden="true" /> : <Check size={24} aria-hidden="true" />}
          {failing ? "Stopped. Nothing was created." : "Ready to deploy"}
        </div>
        <ul>
          {checks.map((check) => {
            const failed = failing && check.failure;
            return (
              <li key={check.name} className={failed ? "is-failed" : undefined}>
                {failed ? <X size={18} aria-hidden="true" /> : <Check size={18} aria-hidden="true" />}
                <span>{check.name}<span className="sr-only">{failed ? ": failed" : ": passed"}</span></span>
                {failed ? <small>{check.failure}</small> : null}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

function ScalingFigure() {
  return (
    <figure className="scaling-figure">
      <svg viewBox="0 0 640 300" role="img" aria-label="Traffic rises steadily. The number of tasks steps up shortly before traffic reaches the limit of the tasks already running.">
        <path d="M0 264H640" stroke="var(--line-strong)" />
        <path d="M0 204H170V144H330V84H640" fill="none" stroke="var(--accent)" strokeWidth="4" />
        <path d="M0 250C120 246 170 222 240 196S360 128 440 112S580 108 640 110" fill="none" stroke="var(--chart-1)" strokeWidth="3" />
        <text x="640" y="68" textAnchor="end">Capacity of running tasks</text>
        <text x="640" y="140" textAnchor="end">Traffic</text>
        <text x="0" y="290">Time</text>
      </svg>
      <figcaption>An illustration, not measured data.</figcaption>
    </figure>
  );
}
