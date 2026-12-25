import { ArrowRight, Check, CloudCog, GitBranch, Rocket } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../app/auth";
import { usePageTitle } from "../app/pageTitle";
import { Brand } from "../components/Brand";

// The example mirrors a dry run of the bundled FastAPI benchmark: 256 CPU, 512 MiB, one task.
const exampleReport = `{
  "status": "passed",
  "checks": {
    "terraform_init": "passed",
    "terraform_validate": "passed",
    "tflint": "passed",
    "checkov": "passed"
  },
  "structural": {
    "aws_provider_constraint": true,
    "no_hardcoded_credentials": true,
    "no_public_ssh": true,
    "cloudforge_naming_prefix": true
  }
}`;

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
          <a href="#how">How it works</a>
          <a href="#checks">Checks</a>
          <a href="#aws">New to AWS</a>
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
          <div className="public-hero-copy">
            <h1 id="hero-title">Your backend. Your AWS. Checked before it ships.</h1>
            <p className="public-lede">
              CloudForge reads your repository, writes the Terraform, and shows you the resources and
              monthly cost before anything is created in your account.
            </p>
            <div className="public-hero-actions">
              <Link className="public-button public-button-primary" to={primary}>
                {primaryLabel} <ArrowRight size={17} aria-hidden="true" />
              </Link>
              <a className="public-button public-button-secondary" href="#how">How it works</a>
            </div>
          </div>

          <div className="product-window" role="group" aria-label="Example deployment plan">
            <div className="product-chrome">
              <span>Example plan / <strong>payments-api</strong></span>
              <span className="badge badge-neutral">Dry run</span>
            </div>
            <div className="product-body">
              <div className="product-pane">
                <h2>Routes found</h2>
                <ul className="product-routes">
                  <li><b>GET</b><span>/health</span></li>
                  <li><b>GET</b><span>/v1/charges</span></li>
                  <li><b>POST</b><span>/v1/charges</span></li>
                  <li><b>POST</b><span>/v1/refunds</span></li>
                </ul>
              </div>
              <div className="product-pane">
                <h2>Checks passed</h2>
                <ul className="product-checks">
                  <li><Check size={16} aria-hidden="true" /> Terraform is valid</li>
                  <li><Check size={16} aria-hidden="true" /> No AWS keys in the code</li>
                  <li><Check size={16} aria-hidden="true" /> No SSH open to the internet</li>
                  <li><Check size={16} aria-hidden="true" /> Names and tags follow the policy</li>
                </ul>
              </div>
              <div className="product-pane">
                <h2>Estimated cost</h2>
                <strong className="product-cost">$35.48</strong>
                <p>a month with one task</p>
                <dl className="product-facts">
                  <div><dt>Resources</dt><dd>17</dd></div>
                  <div><dt>Region</dt><dd>ap-southeast-2</dd></div>
                </dl>
              </div>
            </div>
          </div>
        </section>

        <section className="public-section" id="how">
          <div className="public-section-head">
            <h2>From repository to your account in three steps</h2>
            <p>Every step leaves something you can read. Nothing reaches AWS until the checks have passed.</p>
          </div>
          <ol className="step-grid">
            <li className="step-card">
              <CloudCog size={22} strokeWidth={1.6} aria-hidden="true" />
              <h3>Connect AWS</h3>
              <p>One CloudFormation stack creates a role limited to deployments. You never share an access key, and deleting the stack ends access.</p>
            </li>
            <li className="step-card">
              <GitBranch size={22} strokeWidth={1.6} aria-hidden="true" />
              <h3>Add your repository</h3>
              <p>CloudForge finds the routes, port, and health check in a FastAPI, Flask, or Express backend. Your code isn&apos;t changed.</p>
            </li>
            <li className="step-card">
              <Rocket size={22} strokeWidth={1.6} aria-hidden="true" />
              <h3>Review, then deploy</h3>
              <p>Do a dry run first. When the plan looks right, your backend runs on ECS Fargate behind a public load balancer.</p>
            </li>
          </ol>
        </section>

        <section className="public-section public-split" id="checks">
          <div className="split-copy">
            <h2>A failed check stops the deployment</h2>
            <p>
              The same report comes with every deployment, so you can see what was checked and what wasn&apos;t.
              A tool that isn&apos;t installed is reported as unavailable, never as a pass.
            </p>
            <ul className="gate-list">
              <li><Check size={16} aria-hidden="true" /> The AWS provider version is pinned</li>
              <li><Check size={16} aria-hidden="true" /> CPU and memory are a combination Fargate accepts</li>
              <li><Check size={16} aria-hidden="true" /> Cost is estimated for the most tasks autoscaling can start</li>
              <li><Check size={16} aria-hidden="true" /> You confirm the account and region before a live deployment</li>
            </ul>
          </div>
          <div className="report-card">
            <header>Example validation report</header>
            <pre tabIndex={0}><code>{exampleReport}</code></pre>
          </div>
        </section>

        <section className="public-section public-split" id="aws">
          <ol className="setup-list">
            <li><strong>Create an AWS account</strong><span>New accounts can start on the AWS Free Plan with starter credits.</span></li>
            <li><strong>Protect it</strong><span>Turn on multi-factor sign-in for the root user and set a budget alert.</span></li>
            <li><strong>Launch the CloudForge role</strong><span>The stack opens with its settings already filled in.</span></li>
            <li><strong>Verify, or remove it</strong><span>Test the connection now, and delete the stack whenever you&apos;re done.</span></li>
          </ol>
          <div className="split-copy">
            <h2>New to AWS? Start here.</h2>
            <p>
              The setup guide takes you from no account to a verified connection. You stay the owner of
              everything CloudForge creates, and AWS bills you directly.
            </p>
            <Link className="public-button public-button-secondary" to={user ? "/aws" : "/signup"}>
              {user ? "Open the setup guide" : "Sign up to open the guide"}
            </Link>
          </div>
        </section>

        <section className="public-final">
          <h2>See the plan before you pay for it</h2>
          <Link className="public-button public-button-primary" to={primary}>
            {primaryLabel} <ArrowRight size={17} aria-hidden="true" />
          </Link>
        </section>
      </main>

      <footer className="public-footer">
        <Brand />
        <p>You pay AWS directly for the resources you deploy.</p>
      </footer>
    </div>
  );
}
