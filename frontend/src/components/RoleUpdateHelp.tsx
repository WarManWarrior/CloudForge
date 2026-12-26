import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { api } from "../api/client";
import { CopyButton } from "./CopyButton";

/** The S3 address of the role template, taken from the link CloudForge builds for new roles. */
function templateAddress(quickCreateUrl: string | null | undefined): string | null {
  const query = quickCreateUrl?.split("#")[1]?.split("?")[1];
  return query ? new URLSearchParams(query).get("templateURL") : null;
}

/** How to bring a role made from an older template up to date, without replacing it. */
export function RoleUpdateHelp({ region }: { region: string }) {
  const onboarding = useQuery({
    queryKey: ["aws-onboarding", region, ""],
    queryFn: () => api.awsOnboarding(region),
    staleTime: 60_000,
  });
  const template = templateAddress(onboarding.data?.quick_create_url);
  return (
    <div className="role-update">
      <strong>Update the role in AWS</strong>
      <ol>
        <li>
          <a
            href={`https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks?filteringText=cloudforge`}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open your CloudFormation stacks <ExternalLink size={12} aria-hidden="true" />
          </a>{" "}
          in the account you connected, and select the CloudForge role stack (usually <code>cloudforge-deployer</code>).
        </li>
        <li>Choose <b>Update</b>, make a direct update, then <b>Replace existing template</b>.</li>
        <li>
          {template ? (
            <>Choose <b>Amazon S3 URL</b> and paste the template address. <CopyButton value={template} label="Copy template address" /></>
          ) : (
            <>Choose <b>Upload a template file</b> and use <a href="/api/aws/cloudformation-template" download>the current template</a>.</>
          )}
        </li>
        <li>Keep both parameters as they are, tick the IAM checkbox on the last page, and submit.</li>
        <li>When the stack says <b>UPDATE_COMPLETE</b>, come back and verify the role again.</li>
      </ol>
    </div>
  );
}
