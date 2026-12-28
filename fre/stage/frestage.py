'''
entry point for fre stage subcommands
'''

import click

#from .frerunexample import run_test_function
from . import output_stager

@click.group(help=click.style(" - stage subcommands", fg=(164,29,132)))
def stage_cli():
    ''' entry point to fre run click commands '''

@run_cli.command()
@click.option("--mode", required=True,
    type=click.Choice(['history', 'ascii', 'restart'], case_sensitive=False),
    help="Mode for staging (required). Must be one of: history, ascii, restart.")
@click.option("--verbose", is_flag=True, default=False, required=False,
    help="Enable verbose output.")
@click.argument("exp_name")
@click.argument("work_dir")
@click.argument("arch_dir")
def output(mode, verbose, exp_name, work_dir, arch_dir):
    run_cli.add_command(output_stager.outputStager, name="stage")

